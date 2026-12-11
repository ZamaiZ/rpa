"""Decide, from the downloaded files only, whether a measurement may follow the standard flow."""

from __future__ import annotations

import csv
import json
import time
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path

import pymupdf

from ..adapters.mega.vision import normalize
from ..observability import runlog
from ..domain.due_date import next_business_day
from .boleto import BAD_DIGITS, BOLETO, DUVIDA, GUIA, NAMED_SLIP, Finding, decode_bank_line, scan_file
from .nfse import Hints, Invoice, parse_money, read_invoice


MANIFEST = "medicao.json"
EVIDENCE = "evidencias"
MAX_PAGES = 2  # longer PDFs (contracts, calculation memos, photo reports) are not read


@dataclass(slots=True)
class Review:
    contrato: str
    medicao: str
    fornecedor: str
    valor: str
    data_pagamento: str
    resultado: str = "excecao"
    motivos: list[str] = field(default_factory=list)
    invoice: Invoice | None = None
    vencimento: str = ""
    findings: list[Finding] = field(default_factory=list)
    linha_digitavel: str = ""  # 47 digits; set only when there is exactly one slip
    vencimento_original: str = ""
    arquivo_nf: str = ""
    arquivo_boleto: str = ""
    ignorados: list[str] = field(default_factory=list)  # files left unread: too many pages


def _same_provider(invoice: Invoice, supplier: str) -> bool:
    """Mega names often start with the CNPJ root; otherwise the company name must match."""
    digits = "".join(char for char in supplier[:14] if char.isdigit())
    if len(digits) >= 8 and supplier[:2].isdigit():
        return invoice.provider_id.startswith(digits[:8])
    ours, theirs = normalize(supplier), normalize(invoice.provider_name)
    if not ours or not theirs:
        return False
    return ours in theirs or theirs in ours or SequenceMatcher(None, ours, theirs).ratio() >= 0.85


def _find_invoice(files: list[Path], hints: Hints | None = None) -> tuple[Invoice | None, str, str]:
    """Return the invoice, the name of its file and, without an invoice, why."""
    invoices: dict[tuple[str, str], tuple[Invoice, str]] = {}
    for path in files:
        if path.suffix.casefold() != ".pdf":
            continue
        try:
            invoice = read_invoice(path, hints)
        except Exception:
            continue
        if invoice is not None:
            invoices.setdefault((invoice.provider_id, invoice.number), (invoice, path.name))
    if len(invoices) == 1:
        invoice, name = next(iter(invoices.values()))
        return invoice, name, ""
    if invoices:
        return None, "", "há mais de uma nota fiscal nos anexos"
    return None, "", "não consegui ler uma nota fiscal de serviço nos anexos (sem prestador, tomador, número ou valor legíveis)"


def _slips(findings: list[Finding]) -> dict[str, list[str]]:
    """Distinct bank typed lines and the files each one was read in."""
    slips: dict[str, list[str]] = {}
    for finding in findings:
        if finding.line:
            slips.setdefault(finding.line, []).append(finding.file)
    return slips


def _blocking(findings: list[Finding], slips: dict[str, list[str]]) -> list[Finding]:
    """Drop the slips themselves and the hints that only point at a slip already read."""
    read = {name for names in slips.values() for name in names}
    # A slip inside a zip also explains the name of the zip.
    containers = {name.split(" > ")[0] for name in read}

    def explained(finding: Finding) -> bool:
        if finding.line:
            return True
        if finding.kind not in (BOLETO, DUVIDA) or finding.reason == BAD_DIGITS:
            return False
        return finding.file in (containers if finding.reason == NAMED_SLIP else read)

    return [finding for finding in findings if not explained(finding)]


def _typed(line: str) -> str:
    """The line as printed on the slip; the separators also stop Excel from rounding it."""
    return (
        f"{line[:5]}.{line[5:10]} {line[10:15]}.{line[15:21]} "
        f"{line[21:26]}.{line[26:32]} {line[32]} {line[33:]}"
    )


def page_count(path: Path) -> int | None:
    """Pages of a PDF; None for other files or when it cannot be opened."""
    if path.suffix.casefold() != ".pdf":
        return None
    try:
        with pymupdf.open(path) as document:
            return document.page_count
    except Exception:
        return None


def too_long(path: Path) -> int | None:
    """The page count when the PDF has more than MAX_PAGES pages, else None."""
    pages = page_count(path)
    return pages if pages is not None and pages > MAX_PAGES else None


def review_folder(folder: Path, extra_holidays: Collection[date] = ()) -> Review:
    data = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    review = Review(
        data["contrato"], data["medicao"], data["fornecedor"], data["valor"], data["data_pagamento"]
    )
    problems = review.motivos
    files = [folder / name for name in data["arquivos"]]
    if not data.get("completo"):
        problems.append("os anexos não foram todos baixados")
    for path in files:
        if not path.is_file():
            problems.append(f"arquivo ausente: {path.name}")
    files = [path for path in files if path.is_file()]
    if not files:
        problems.append("sem anexos")

    unread = []
    for path in files:
        pages = too_long(path)
        if pages is not None:
            review.ignorados.append(f"{path.name} ({pages} páginas)")
            runlog.event("conferencia:ignorado", arquivo=path.name, paginas=pages)
            print(f"    ignorado (mais de {MAX_PAGES} páginas): {path.name}")
            unread.append(path)
    files = [path for path in files if path not in unread]
    for path in files:
        started = time.monotonic()
        review.findings += scan_file(path, folder / EVIDENCE)
        print(f"    conferido em {time.monotonic() - started:.1f}s: {path.name}")
        runlog.event("conferencia:arquivo", arquivo=path.name, segundos=round(time.monotonic() - started, 2),
                     achados=[f"{f.kind}:{f.reason}" for f in review.findings if f.file == path.name][:30])
    slips = _slips(review.findings)
    for finding in _blocking(review.findings, slips):
        where = finding.file + (f" pág. {finding.page}" if finding.page else "")
        problems.append(f"{finding.kind}: {finding.reason} [{where}]")

    amount = parse_money(review.valor)
    invoice, review.arquivo_nf, why = _find_invoice(files, Hints(amount, tuple(path.name for path in files)))
    review.invoice = invoice
    if invoice is None:
        problems.append(why)
    else:
        runlog.event("conferencia:nota", arquivo=review.arquivo_nf, leitor=invoice.layer or "modelo",
                     numero=invoice.number, valor=str(invoice.amount), incertos=list(invoice.uncertain))
        print(f"    nota {invoice.number} lida ({invoice.layer or 'modelo'}): {invoice.provider_name}, {invoice.amount}")
        if invoice.uncertain:
            problems.append(f"nota lida com dúvida em: {', '.join(invoice.uncertain)} [{review.arquivo_nf}]")
        if amount is None or amount != invoice.amount:
            problems.append(f"valor da nota {invoice.amount} diferente do valor da medição {review.valor}")
        if not _same_provider(invoice, review.fornecedor):
            problems.append(f"prestador da nota ({invoice.provider_name}) não confere com o fornecedor")
        # With several accounts the launch picks the one registered in Mega, or stops.
        if not slips and invoice.bank is None and invoice.bank_options < 2:
            if invoice.mentions_pix:
                reason = "a nota só traz chave Pix, sem conta bancária"
            else:
                reason = "a nota não traz conta bancária completa"
            problems.append(reason)

    if len(slips) > 1:
        names = sorted({name for found in slips.values() for name in found})
        problems.append(f"há {len(slips)} boletos diferentes [{', '.join(names)}]")
    elif slips:
        _check_slip(review, *next(iter(slips.items())), amount, extra_holidays)
    else:
        try:
            due = datetime.strptime(review.data_pagamento, "%d/%m/%Y").date()
            review.vencimento = f"{next_business_day(due, extra_holidays):%d/%m/%Y}"
        except ValueError:
            problems.append("data de pagamento ilegível")

    if problems:
        slip_involved = slips or any(finding.kind in (BOLETO, GUIA) for finding in review.findings)
        review.resultado = "excecao_boleto" if slip_involved else "excecao"
    else:
        review.resultado = "apto_boleto" if slips else "apto_deposito"
        if invoice is not None and invoice.retentions:
            review.resultado += "_conferir_retencao"
    runlog.event("conferencia:resultado", contrato=review.contrato, medicao=review.medicao,
                 resultado=review.resultado, problemas=list(review.motivos) + problems,
                 vencimento=review.vencimento, nota=invoice.number if invoice else None,
                 valor_nota=str(invoice.amount) if invoice else None, valor_medicao=review.valor)
    return review


def _check_slip(
    review: Review,
    line: str,
    files: list[str],
    amount: Decimal | None,
    extra_holidays: Collection[date],
) -> None:
    """Compare the only slip with the invoice and the measurement, and take its due date."""
    slip_amount, due = decode_bank_line(line)
    review.linha_digitavel = line
    # A slip inside the invoice file is attached to Mega only once.
    review.arquivo_boleto = review.arquivo_nf if review.arquivo_nf in files else files[0]
    if review.invoice is not None and slip_amount != review.invoice.amount:
        review.motivos.append(f"valor do boleto {slip_amount} diferente do valor da nota {review.invoice.amount}")
    if slip_amount != amount:
        review.motivos.append(f"valor do boleto {slip_amount} diferente do valor da medição {review.valor}")
    if due is None:
        review.motivos.append("o boleto não traz vencimento na linha digitável")
        return
    review.vencimento_original = f"{due:%d/%m/%Y}"
    review.vencimento = f"{next_business_day(due, extra_holidays):%d/%m/%Y}"


def write_review(path: Path, reviews: list[Review]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target, delimiter=";")
        writer.writerow(
            ["contrato", "medicao", "fornecedor", "valor", "data_pagamento", "vencimento", "resultado",
             "nota", "emissao", "retencoes", "motivos", "evidencias",
             "linha_digitavel", "vencimento_original", "arquivo_nf", "arquivo_boleto", "ignorados"]
        )
        for item in reviews:
            invoice = item.invoice
            retentions = " | ".join(f"{k} {v}" for k, v in invoice.retentions.items()) if invoice else ""
            writer.writerow(
                [
                    item.contrato,
                    item.medicao,
                    item.fornecedor,
                    item.valor,
                    item.data_pagamento,
                    item.vencimento,
                    item.resultado,
                    invoice.number if invoice else "",
                    f"{invoice.issued_on:%d/%m/%Y}" if invoice else "",
                    retentions,
                    " | ".join(item.motivos),
                    " | ".join(sorted({f.evidence for f in item.findings if f.evidence})),
                    _typed(item.linha_digitavel) if item.linha_digitavel else "",
                    item.vencimento_original,
                    item.arquivo_nf,
                    item.arquivo_boleto,
                    " | ".join(item.ignorados),
                ]
            )


def review_period(folder: Path, extra_holidays: Collection[date] = ()) -> list[Review]:
    """Review every measurement folder below a period folder and write conferencia.csv."""
    reviews = []
    for manifest in sorted(folder.glob(f"*/{MANIFEST}")):
        if json.loads(manifest.read_text(encoding="utf-8")).get("sem_nf"):
            continue  # left out by the attachment names in Mega; nothing was downloaded
        review = review_folder(manifest.parent, extra_holidays)
        reviews.append(review)
        print(f"Medição {review.medicao}: {review.resultado}")
        for reason in review.motivos:
            print(f"    {reason}")
        # Written after each one, so a stop keeps what was already checked.
        write_review(folder / "conferencia.csv", reviews)
    if reviews:
        print(f"Conferência em {folder / 'conferencia.csv'}")
    return reviews
