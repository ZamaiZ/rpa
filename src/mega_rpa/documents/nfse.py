"""Read a service invoice from its PDF text layer.

Only the national DANFSe and the São Paulo city NFS-e are accepted. Anything else is
reported instead of guessed.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from .ocr import PdfOcrEngine, read_strip
from .pdf import extract_pdf


@dataclass(frozen=True, slots=True)
class BankAccount:
    bank: str
    agency: str
    account: str


@dataclass(frozen=True, slots=True)
class Invoice:
    number: str
    issued_on: date
    provider_id: str
    provider_name: str
    customer_id: str
    customer_name: str
    amount: Decimal
    retentions: dict[str, Decimal]
    bank: BankAccount | None
    mentions_pix: bool
    bank_options: int = 0  # accounts written on the invoice; more than one is not guessed
    pix_key: str = ""
    banks: tuple[BankAccount, ...] = ()


def parse_money(text: str) -> Decimal | None:
    """'R$ 22.000,00' to Decimal; None for '-' or anything else."""
    match = re.fullmatch(r"\s*(?:R\$)?\s*(\d{1,3}(?:\.\d{3})*|\d+),(\d{2})\s*", text)
    if not match:
        return None
    return Decimal(f"{match.group(1).replace('.', '')}.{match.group(2)}")


def _key(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed.casefold() if char.isalnum())


def _after(lines: list[str], label: str, start: int = 0) -> str:
    wanted = _key(label)
    for index in range(start, len(lines) - 1):
        if _key(lines[index]) == wanted:
            return lines[index + 1].strip()
    return ""


def _section(lines: list[str], title: str) -> int | None:
    wanted = _key(title)
    return next((index for index, line in enumerate(lines) if _key(line) == wanted), None)


_LABELLED = re.compile(
    r"banco\s*:?\s*(?P<bank>[^,;|\n]{2,40}?)\s*[,;|.\-]?\s*"
    r"ag(?:[êe]ncia|\.)?\s*:?\s*(?P<agency>\d{1,6}(?:-\w)?)\s*[,;|.\-]?\s*"
    r"(?:conta(?:\s+corrente)?|c\s*[/|1Il]\s*c|cc)\s*:?\s*(?P<account>\d[\d.\-]{2,20}\w)",
    re.IGNORECASE,
)
# "BRASIL AG. 2417-1 C/C 20.544-3": the bank is the single word before "AG.".
_COMPACT = re.compile(
    r"\b(?P<bank>[A-Za-zÀ-ÿ]{3,})\s+ag(?:[êe]ncia|\.)\s*:?\s*(?P<agency>\d{1,6}(?:-\w)?)\s*[,;|.\-]?\s*"
    r"(?:conta(?:\s+corrente)?|c\s*[/|1Il]\s*c|cc)\s*:?\s*(?P<account>\d[\d.\-]{2,20}\w)",
    re.IGNORECASE,
)


def bank_accounts(text: str) -> list[BankAccount]:
    """Every distinct account written on the invoice, in reading order."""
    found: list[BankAccount] = []
    seen: set[tuple[str, str]] = set()
    text = re.sub(r"(\d)\s*-\s*(\d)", r"\1-\2", text)  # OCR splits "20.544-3" as "20.544- 3"
    for pattern in (_LABELLED, _COMPACT):
        for match in pattern.finditer(text):
            account = BankAccount(match["bank"].strip(), match["agency"], match["account"].rstrip("."))
            digits = (re.sub(r"\D", "", account.agency), re.sub(r"\D", "", account.account))
            if digits not in seen:
                seen.add(digits)
                found.append(account)
    return found


def _bank_account(text: str) -> BankAccount | None:
    """The account of the invoice; None when there is none or when there is more than one."""
    found = bank_accounts(text)
    return found[0] if len(found) == 1 else None


_PIX_KEY = re.compile(r"(?:chave\s*)?pix\s*(?:\([^)]*\))?\s*[:\-]?\s*(?P<key>[\w.@+/\-]{6,60})", re.IGNORECASE)


def pix_key(text: str) -> str:
    """The Pix key written after the word Pix; empty when only the word is there."""
    for match in _PIX_KEY.finditer(text):
        key = match["key"].rstrip(".,;")
        if any(char.isdigit() for char in key) or "@" in key:
            return key
    return ""


def _find(lines: list[str], wanted: str, start: int = 0) -> int | None:
    """Index of the first line whose letters and digits contain the wanted label."""
    wanted = _key(wanted)
    return next((i for i in range(start, len(lines)) if wanted in _key(lines[i])), None)


def bank_region(lines: list[str], kind: str | None) -> str:
    """The part of the invoice where the provider writes its bank data.

    São Paulo: the service description. National: the operation parties, the service
    description and the complementary information. Without the anchors, the whole text.
    """
    parts: list[str] = []
    if kind == "sp":
        begin = _find(lines, "DISCRIMINAÇÃO DE SERVIÇOS")
        if begin is not None:
            end = _find(lines, "VALOR TOTAL DO SERVIÇO", begin)
            parts.append(" ".join(lines[begin:end]))
    elif kind == "danfse":
        begin = _find(lines, "DESTINATÁRIO DA OPERAÇÃO")
        if begin is None:
            begin = _find(lines, "INTERMEDIÁRIO DA OPERAÇÃO")
        if begin is not None:
            end = _find(lines, "TRIBUTAÇÃO MUNICIPAL", begin)
            parts.append(" ".join(lines[begin:end]))
        extra = _find(lines, "INFORMAÇÕES COMPLEMENTARES")
        if extra is not None:
            parts.append(" ".join(lines[extra:]))
    return " ".join(parts) if parts and bank_accounts(" ".join(parts)) else " ".join(lines)


def _bank_data(lines: list[str], kind: str) -> dict:
    region = bank_region(lines, kind)
    banks = bank_accounts(region)
    return {
        "bank": banks[0] if len(banks) == 1 else None,
        "mentions_pix": bool(re.search(r"\bpix\b", region, re.IGNORECASE)),
        "bank_options": len(banks),
        "pix_key": pix_key(region),
        "banks": tuple(banks),
    }


def parse_danfse(text: str) -> Invoice | None:
    """Return the invoice, or None when the text is not a complete, unambiguous DANFSe."""
    if "danfse" not in _key(text):
        return None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    provider = _section(lines, "PRESTADOR / FORNECEDOR")
    customer = _section(lines, "TOMADOR / ADQUIRENTE")
    number = _after(lines, "NÚMERO DA NFS-e")
    issued = re.match(r"(\d{2}/\d{2}/\d{4})", _after(lines, "DATA E HORA DA EMISSÃO DA NFS-e"))
    amount = parse_money(_after(lines, "VALOR DA OPERAÇÃO / SERVIÇO"))
    if provider is None or customer is None or not number.isdigit() or not issued or amount is None:
        return None
    provider_id = re.sub(r"\D", "", _after(lines, "CNPJ / CPF / NIF", provider))
    customer_id = re.sub(r"\D", "", _after(lines, "CNPJ / CPF / NIF", customer))
    if len(provider_id) not in (11, 14) or len(customer_id) not in (11, 14):
        return None

    retentions: dict[str, Decimal] = {}
    iss = _key(_after(lines, "Retenção do ISSQN"))
    if iss.startswith("retido"):
        retentions["ISS"] = parse_money(_after(lines, "ISSQN Apurado")) or Decimal("0")
    for name, label in (
        ("IRRF", "IRRF"),
        ("INSS", "Contribuição Previdenciária - Retida"),
        ("PIS/COFINS/CSLL", "Contribuições Sociais - Retidas"),
    ):
        value = parse_money(_after(lines, label))
        if value:
            retentions[name] = value

    return Invoice(
        number=number,
        issued_on=datetime.strptime(issued.group(1), "%d/%m/%Y").date(),
        provider_id=provider_id,
        provider_name=_after(lines, "Nome / Nome Empresarial", provider),
        customer_id=customer_id,
        customer_name=_after(lines, "Nome / Nome Empresarial", customer),
        amount=amount,
        retentions=retentions,
        **_bank_data(lines, "danfse"),
    )


_CNPJ_CPF = re.compile(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{3}\.\d{3}\.\d{3}-\d{2}")


def _first_id(lines: list[str]) -> int | None:
    return next((index for index, line in enumerate(lines) if _CNPJ_CPF.fullmatch(line)), None)


def parse_sao_paulo(text: str) -> Invoice | None:
    """Return the invoice, or None when the text is not a complete São Paulo city NFS-e.

    The text layer lists a block of labels and then the block of their values.
    """
    if _key("PREFEITURA DO MUNICÍPIO DE SÃO PAULO") not in _key(text):
        return None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    flat = " ".join(lines)
    provider = _section(lines, "PRESTADOR DE SERVIÇOS")
    customer = _section(lines, "TOMADOR DE SERVIÇOS")
    middle = _section(lines, "INTERMEDIÁRIO DE SERVIÇOS")
    header = re.search(r"\b(\d{8}) (\d{2}/\d{2}/\d{4}) \d{2}:\d{2}:\d{2}\b", flat)
    total = re.search(r"VALOR TOTAL DO SERVI[ÇC]O\s*=\s*(R\$\s*[\d.]+,\d{2})", flat)
    if provider is None or customer is None or middle is None or not header or not total:
        return None
    seller, buyer = lines[provider + 1 : customer], lines[customer + 1 : middle]
    seller_at, buyer_at = _first_id(seller), _first_id(buyer)
    if seller_at is None or not buyer_at:
        return None
    # The provider name follows its CNPJ and registration; the customer name precedes the CNPJ.
    provider_name = next(
        (line for line in seller[seller_at + 1 :] if any(char.isalpha() for char in line)), ""
    )
    amount = parse_money(total.group(1))
    if not provider_name or amount is None:
        return None

    retentions: dict[str, Decimal] = {}
    if "issdestanfseseraretido" in _key(flat):
        iss = re.search(r"\d,\d{2}% (\d[\d.]*,\d{2})", flat)
        retentions["ISS"] = (parse_money(iss.group(1)) if iss else None) or Decimal("0")
    taxes = _section(lines, "IPI (R$)")
    if taxes is not None:
        for offset, name in enumerate(("INSS", "IRRF"), start=1):
            value = parse_money(lines[taxes + offset]) if taxes + offset < len(lines) else None
            if value:
                retentions[name] = value

    return Invoice(
        number=str(int(header.group(1))),
        issued_on=datetime.strptime(header.group(2), "%d/%m/%Y").date(),
        provider_id=re.sub(r"\D", "", seller[seller_at]),
        provider_name=provider_name,
        customer_id=re.sub(r"\D", "", buyer[buyer_at]),
        customer_name=buyer[buyer_at - 1],
        amount=amount,
        retentions=retentions,
        **_bank_data(lines, "sp"),
    )


def kind_of(text: str) -> str | None:
    """'sp' or 'danfse' from the header text of an invoice, None for anything else."""
    key = _key(text)
    if "danfse" in key or "documentoauxiliardanfse" in key:
        return "danfse"
    if "prefeituradomunicipiodesaopaulo" in key:
        return "sp"
    return None


# The header (title block) of both layouts fits in the top fifth of the page.
_HEADER = 0.22


def classify(path: Path) -> str | None:
    """Tell the invoice type reading only the header; None when it is not an invoice we read.

    A text layer is free to read. A scanned first page costs one OCR of its top strip,
    not of the whole page.
    """
    import pymupdf

    with pymupdf.open(path) as document:
        if document.is_encrypted or document.page_count == 0:
            return None
        text = "\n".join(page.get_text("text") for page in document)
        if text.strip():
            return kind_of(text)
        return kind_of(read_strip(document[0], 0.0, _HEADER))


def read_invoice(path: Path) -> Invoice | None:
    if classify(path) is None:
        return None
    content = extract_pdf(path, PdfOcrEngine())
    text = "\n".join(page.text for page in content.pages)
    return parse_danfse(text) or parse_sao_paulo(text)
