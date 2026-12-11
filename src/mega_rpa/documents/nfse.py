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
    layer: str = ""  # which reader understood it: danfse, sp or generic
    uncertain: tuple[str, ...] = ()  # fields read without a second source that agrees


@dataclass(frozen=True, slots=True)
class Hints:
    """What the measurement already says about the invoice; used to confirm what is read."""

    amount: Decimal | None = None
    file_names: tuple[str, ...] = ()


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


_MONEY = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}")
_DATE = re.compile(r"\d{2}/\d{2}/\d{4}")
_ACCESS_KEY = re.compile(r"chave\s+de\s+acesso[^\d]{0,60}((?:\d[\s.]?){50})", re.IGNORECASE)


def _has(line: str, *parts: str) -> bool:
    """True when the letters and digits of the line contain every part (OCR drops accents)."""
    key = _key(line)
    return all(_key(part) in key for part in parts)


def _first(lines: list[str], start: int, *parts: str) -> int | None:
    return next((i for i in range(start, len(lines)) if _has(lines[i], *parts)), None)


def _party(block: list[str]) -> tuple[str, str]:
    """(id, name) of the provider or customer block of a municipal invoice."""
    identity = ""
    for line in block:
        found = _CNPJ_CPF.search(line)
        if found:
            identity = re.sub(r"\D", "", found.group())
            break
    name = ""
    for index, line in enumerate(block[:-1]):
        key = _key(line)
        if "social" in key and "fantasia" not in key and len(line) <= 30:
            name = block[index + 1].strip()
            break
    return identity, name


def _number_from_key(text: str, issued: date | None) -> tuple[str, str] | None:
    """(number, provider id) from the 50 digit access key of the national NFS-e."""
    found = _ACCESS_KEY.search(text)
    if not found:
        return None
    digits = re.sub(r"\D", "", found.group(1))
    if len(digits) != 50:
        return None
    sequence = digits[23:36]
    if issued and sequence.startswith(str(issued.year)):
        sequence = sequence[4:]
    return str(int(sequence)), digits[9:23]


def parse_generic(text: str, hints: Hints | None = None) -> Invoice | None:
    """Read a municipal service invoice by its labels, whatever the city's layout.

    Layouts of the ABRASF family share the sections Prestador, Tomador, Serviço and Valores.
    Fields that cannot be confirmed are listed in `uncertain`; the review decides what to do.
    """
    hints = hints or Hints()
    key = _key(text)
    if "prestador" not in key or ("tomador" not in key and "destinatario" not in key):
        return None
    if "notafiscaldeservi" not in key and "nfse" not in key:
        return None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    provider = _first(lines, 0, "prestador", "servi")
    if provider is None:
        provider = _first(lines, 0, "prestador")
    customer = None if provider is None else _first(lines, provider + 1, "tomador")
    if provider is None or customer is None:
        return None
    end = next(
        (i for i in range(customer + 1, len(lines))
         if _has(lines[i], "servi", "prestado") or _has(lines[i], "descri", "servi")
         or _has(lines[i], "discrimina")),
        len(lines),
    )
    provider_id, provider_name = _party(lines[provider + 1 : customer])
    customer_id, customer_name = _party(lines[customer + 1 : end])
    if len(provider_id) not in (11, 14) or len(customer_id) not in (11, 14) or not provider_name:
        return None
    uncertain: list[str] = []

    issued: date | None = None
    for index, line in enumerate(lines):
        if _has(line, "emiss"):
            window = " ".join(lines[index : index + 3])
            found = _DATE.search(window)
            if found:
                issued = datetime.strptime(found.group(), "%d/%m/%Y").date()
                break
    if issued is None:
        found = _DATE.search(text)
        if not found:
            return None
        issued = datetime.strptime(found.group(), "%d/%m/%Y").date()
        uncertain.append("emissão")

    named = {re.sub(r"^0+", "", token) for name in hints.file_names for token in re.findall(r"\d{3,}", name)}
    number = ""
    from_key = _number_from_key(text, issued)
    if from_key and from_key[1] == provider_id:
        number = from_key[0]
    if not number:
        label = re.search(r"\bnota\s*(?:fiscal)?\s*[:n°º]*\s*(\d{4,13})\b", text, re.IGNORECASE)
        if label:
            digits = label.group(1)
            digits = digits[4:] if digits.startswith(str(issued.year)) and len(digits) > 6 else digits
            number = re.sub(r"^0+", "", digits)
    if not number and named:
        number = sorted(named)[0]
        uncertain.append("número")
    if not number:
        return None

    amounts: list[Decimal] = []
    first_row: list[Decimal | None] = []
    begin = _first(lines, 0, "valores")
    if begin is not None:
        stop = _first(lines, begin + 1, "outras", "informa")
        stop = len(lines) if stop is None else stop
        amounts = [parse_money(line) for line in lines[begin:stop] if _MONEY.fullmatch(line)]
        amounts = [value for value in amounts if value is not None]
        ibs = _first(lines, begin + 1, "ibs")  # the second row of Valores starts at its labels
        first_row = [
            parse_money(line) for line in lines[begin : ibs if ibs is not None and ibs < stop else stop]
            if _MONEY.fullmatch(line)
        ]
    if hints.amount is not None and hints.amount in amounts:
        amount = hints.amount
    else:
        labelled = re.search(r"valor\s+(?:total|dos\s+servi\S+)[^\d]{0,30}(\d[\d.]*,\d{2})", text, re.IGNORECASE)
        amount = parse_money(labelled.group(1)) if labelled else (amounts[0] if amounts else None)
        if amount is None or amount <= 0:
            return None
        uncertain.append("valor")

    retentions: dict[str, Decimal] = {}
    federal = _first(lines, 0, "tributos", "federais")
    if federal is not None and begin is not None and federal < begin:
        values = [parse_money(line) for line in lines[federal:begin] if _MONEY.fullmatch(line)]
        if len(values) == 6 and all(value is not None for value in values):
            for name, position in (("INSS", 0), ("IRRF", 1), ("PIS/COFINS/CSLL", 4)):
                if values[position]:
                    retentions[name] = values[position]
    if begin is not None and len(first_row) >= 8 and first_row[7]:
        # The first row of Valores has 8 columns; a number in the last one (ISS Retido) means withheld.
        retentions["ISS"] = first_row[7]

    return Invoice(
        number=number,
        issued_on=issued,
        provider_id=provider_id,
        provider_name=provider_name,
        customer_id=customer_id,
        customer_name=customer_name,
        amount=amount,
        retentions=retentions,
        layer="generic",
        uncertain=tuple(uncertain),
        **_bank_data(lines, None),
    )


def kind_of(text: str) -> str | None:
    """'sp', 'danfse' or 'generic' from the header text of an invoice, None for anything else."""
    key = _key(text)
    # "da NFS-e" in running text also squeezes to "danfse"; the real title is one word.
    if re.search(r"danfse", text, re.IGNORECASE) or "documentoauxiliardanfse" in key:
        return "danfse"
    if "prefeituradomunicipiodesaopaulo" in key:
        return "sp"
    if "notafiscaldeservi" in key or "nfse" in key:
        return "generic"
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


def read_invoice(path: Path, hints: Hints | None = None) -> Invoice | None:
    """Read the service invoice in a PDF; None when it is not one or cannot be understood.

    Without a recognisable header the whole page is still read (the title may be a logo),
    unless the file says it is a payment slip.
    """
    if classify(path) is None and "boleto" in _key(path.stem):
        return None
    content = extract_pdf(path, PdfOcrEngine())
    text = "\n".join(page.text for page in content.pages)
    return parse_danfse(text) or parse_sao_paulo(text) or parse_generic(text, hints)
