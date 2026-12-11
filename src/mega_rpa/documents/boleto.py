"""Look for payment slips inside every attachment of a measurement, by content.

Everything relevant is reported as a finding, including doubts and files that
cannot be opened; review.py decides what keeps a measurement out of the
standard flow. Everything runs locally.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import unicodedata
import zipfile
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree

import cv2
import numpy as np
import pymupdf

from ..adapters.mega.vision import Box, read_text
from .nfse import kind_of
from .ocr import read_boxes, read_strip


_DPI = 170
# Change when detection rules change, so that remembered results are read again.
_CACHE_VERSION = "4"
_IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".gif", ".webp"}
_TEXT_TYPES = {".txt", ".htm", ".html", ".csv"}
_OFFICE_TYPES = {".docx", ".xlsx", ".xlsm", ".pptx"}
_MAX_NESTING = 2
_MAX_ENTRY_BYTES = 80 * 1024 * 1024

BOLETO = "boleto"
GUIA = "guia_ou_conta"
PIX = "pix"
DUVIDA = "duvida"
COMPROVANTE = "comprovante"
NAO_VERIFICADO = "nao_verificado"

# review.py never discards this doubt: it may be a second slip that was misread.
BAD_DIGITS = "número no formato de linha digitável, com dígito que não confere"
NAMED_SLIP = "o nome do arquivo diz boleto"


@dataclass(frozen=True, slots=True)
class Finding:
    kind: str
    file: str
    page: int | None
    reason: str
    evidence: str | None = None
    line: str | None = None  # the 47 digits of a bank slip


@dataclass(slots=True)
class _Line:
    text: str
    rect: tuple[int, int, int, int] | None = None


@dataclass(slots=True)
class _Signal:
    kind: str
    reason: str
    rects: list[tuple[int, int, int, int]] = field(default_factory=list)
    line: str | None = None


# --- typed lines (linha digitável) ------------------------------------------


_SEP = r"[ .\-]*"


def _digits(count: int) -> str:
    return _SEP.join([r"\d"] * count)


# 47 digits: bank slip. 48 digits starting with 8: utility bills and tax slips.
_BANK_LINE = re.compile(rf"(?<!\d){_digits(47)}(?!\d)")
_COLLECTION_LINE = re.compile(rf"(?<!\d)8{_SEP}{_digits(47)}(?!\d)")


def _mod10(number: str) -> int:
    total = 0
    for index, char in enumerate(reversed(number)):
        product = int(char) * (2 if index % 2 == 0 else 1)
        total += product // 10 + product % 10
    return (10 - total % 10) % 10


def _weighted(number: str) -> int:
    return sum(int(char) * (2 + index % 8) for index, char in enumerate(reversed(number)))


def valid_bank_line(digits: str) -> bool:
    if len(digits) != 47:
        return False
    for start, end in ((0, 9), (10, 20), (21, 31)):
        if _mod10(digits[start:end]) != int(digits[end]):
            return False
    barcode = digits[0:4] + digits[33:47] + digits[4:9] + digits[10:20] + digits[21:31]
    check = 11 - _weighted(barcode) % 11
    return int(digits[32]) == (1 if check in (0, 10, 11) else check)


def barcode_from_line(digits: str) -> str:
    """The 44 digits of the barcode that a 47 digit bank typed line stands for."""
    return digits[0:4] + digits[32] + digits[33:47] + digits[4:9] + digits[10:20] + digits[21:31]


def line_from_barcode(code: str) -> str | None:
    """The 47 digit typed line of a 44 digit bank barcode; None when its check digit fails."""
    if len(code) != 44 or not code.isdigit() or code[0] == "8":
        return None
    body = code[:4] + code[5:]
    check = 11 - _weighted(body) % 11
    if int(code[4]) != (1 if check in (0, 10, 11) else check):
        return None
    free = code[19:]
    fields = (code[:4] + free[:5], free[5:15], free[15:25])
    line = "".join(f"{field}{_mod10(field)}" for field in fields) + code[4] + code[5:19]
    return line if valid_bank_line(line) else None


def _read_barcodes(image: np.ndarray) -> list[str]:
    """Digits of the ITF barcodes in the image (payment slips use Interleaved 2 of 5)."""
    try:
        import zxingcpp
    except ImportError:
        return []
    found: list[str] = []
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    for candidate in (image, gray, cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)):
        for result in zxingcpp.read_barcodes(candidate):
            digits = re.sub(r"\D", "", result.text)
            if len(digits) in (44, 48) and digits not in found:
                found.append(digits)
        if found:
            break
    return found


def decode_bank_line(digits: str, today: date | None = None) -> tuple[Decimal, date | None]:
    """Amount and due date written in a valid bank typed line.

    The due date is a day count that restarted on 22/02/2025 (back to 1000), so
    each count means two dates, 9000 days apart; the one nearer today is taken.
    """
    amount = Decimal(int(digits[37:47])).scaleb(-2)
    factor = int(digits[33:37])
    if factor < 1000:
        return amount, None
    today = today or date.today()
    first = date(1997, 10, 7) + timedelta(days=factor)
    return amount, min((first, first + timedelta(days=9000)), key=lambda day: abs(day - today))


def valid_collection_line(digits: str) -> bool:
    if len(digits) != 48 or digits[0] != "8" or digits[2] not in "6789":
        return False
    for start in range(0, 48, 12):
        block, given = digits[start : start + 11], int(digits[start + 11])
        if digits[2] in "67":
            expected = _mod10(block)
        else:
            remainder = _weighted(block) % 11
            expected = 0 if remainder in (0, 1) else 11 - remainder
        if given != expected:
            return False
    return True


# --- text and drawing signals -----------------------------------------------


def _plain(text: str) -> str:
    """Lower case without accents, keeping spaces."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed.casefold() if not unicodedata.combining(char))


def _squeeze(text: str) -> str:
    return "".join(char for char in _plain(text) if char.isalnum())


# Searched without spaces, because OCR often drops them.
_SLIP_PHRASES = {
    "ficha de compensação": "fichadecompensacao",
    "recibo do pagador": "recibodopagador",
    "recibo do sacado": "recibodosacado",
    "nosso número": "nossonumero",
    "pagável em qualquer banco": "pagavelemqualquer",
    "pagável preferencialmente": "pagavelpreferencial",
    "linha digitável": "linhadigitavel",
    "local de pagamento": "localdepagamento",
    "autenticação mecânica": "autenticacaomecanica",
    "sacador/avalista": "sacadoravalista",
    "código do beneficiário": "codigodobeneficiario",
}
_GUIDE_PHRASES = {
    "documento de arrecadação": "documentodearrecadacao",
    "guia de recolhimento": "guiaderecolhimento",
    "guia da previdência": "guiadaprevidencia",
}


_CHECKLIST_ITEM = re.compile(r"\s*\d{1,2}(?:\.\d{1,2}){1,3}\s+[^\W\d]")


def _text_signals(lines: Sequence[_Line]) -> list[_Signal]:
    signals: list[_Signal] = []
    joined = " ".join(line.text for line in lines)
    squeezed = _squeeze(joined)
    # A numbered checklist item ("3.2.2 DARF e comprovante de pagamento") only asks for one.
    unnumbered = _squeeze(" ".join(line.text for line in lines if not _CHECKLIST_ITEM.match(line.text)))
    receipt = "comprovantedepagamento" in unnumbered or "pagamentoefetuado" in unnumbered
    note = " (parece comprovante de pagamento)" if receipt else ""

    unreadable: list[_Line] = []
    for line in lines:
        rects = [line.rect] if line.rect else []
        for match in _COLLECTION_LINE.finditer(line.text):
            digits = re.sub(r"\D", "", match.group())
            if valid_collection_line(digits):
                signals.append(_Signal(GUIA, f"linha digitável de guia ou conta{note}", rects))
            else:
                unreadable.append(line)
        for match in _BANK_LINE.finditer(line.text):
            digits = re.sub(r"\D", "", match.group())
            if valid_bank_line(digits):
                signals.append(_Signal(BOLETO, f"linha digitável de boleto{note}", rects, digits))
            elif not any(signal.rects == rects for signal in signals):
                unreadable.append(line)
    if unreadable and not any(signal.kind in (BOLETO, GUIA) for signal in signals):
        rects = [line.rect for line in unreadable if line.rect]
        signals.append(_Signal(DUVIDA, BAD_DIGITS, rects))

    def rects_for(keys: Sequence[str]) -> list[tuple[int, int, int, int]]:
        return [line.rect for line in lines if line.rect and any(key in _squeeze(line.text) for key in keys)]

    slip = [label for label, key in _SLIP_PHRASES.items() if key in squeezed]
    if re.search(r"\bcedente\b", _plain(joined)):
        slip.append("cedente")
    if slip:
        keys = [_SLIP_PHRASES.get(label, label) for label in slip]
        signals.append(
            _Signal(BOLETO if len(slip) > 1 else DUVIDA, f"expressões de boleto: {', '.join(slip)}{note}", rects_for(keys))
        )
    guide = [label for label, key in _GUIDE_PHRASES.items() if key in squeezed]
    if guide:
        signals.append(_Signal(GUIA, f"{', '.join(guide)}{note}", rects_for([_GUIDE_PHRASES[item] for item in guide])))
    if "br.gov.bcb.pix" in _plain(joined).replace(" ", ""):
        signals.append(_Signal(PIX, "código Pix copia e cola", rects_for(["brgovbcbpix"])))
    if "boleto" in squeezed:
        signals.append(_Signal(DUVIDA, "o texto menciona boleto", rects_for(["boleto"])))
    if receipt:
        keys = ["comprovantedepagamento", "pagamentoefetuado"]
        signals.append(_Signal(COMPROVANTE, "parece comprovante de pagamento", rects_for(keys)))
    return signals


def find_barcode(image: np.ndarray) -> tuple[int, int, int, int] | None:
    """Find a wide strip of vertical bars, like the barcode of a payment slip."""
    page_width = image.shape[1]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    dark = (gray < 128).astype(np.uint8)
    # Keep only dark pixels that continue vertically: text disappears, bars stay.
    tall = max(12, page_width // 60)
    bars = cv2.erode(dark, np.ones((tall, 1), np.uint8))
    joined = cv2.morphologyEx(bars, cv2.MORPH_CLOSE, np.ones((1, max(5, page_width // 120)), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(joined)
    for index in range(1, count):
        left, top, width, height, _ = stats[index]
        if width < page_width * 0.2 or height < 5 or width < height * 3:
            continue
        row = bars[top + height // 2, left : left + width]
        if np.count_nonzero(np.diff(row.astype(np.int8)) == 1) >= 40:
            return int(left), max(0, int(top) - tall // 2), int(left + width), int(top + height) + tall // 2
    return None


def _pix_qr(image: np.ndarray) -> list[tuple[int, int, int, int]]:
    try:
        found, texts, points, _ = cv2.QRCodeDetector().detectAndDecodeMulti(image)
    except cv2.error:
        return []
    if not found:
        return []
    rects = []
    for text, corners in zip(texts, points):
        if "br.gov.bcb.pix" in text.casefold():
            xs, ys = corners[:, 0], corners[:, 1]
            rects.append((int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())))
    return rects


# --- pages ------------------------------------------------------------------


def _render(page: pymupdf.Page) -> np.ndarray:
    pixels = page.get_pixmap(dpi=_DPI, alpha=False, colorspace=pymupdf.csRGB)
    array = np.frombuffer(pixels.samples, np.uint8).reshape(pixels.height, pixels.width, 3)
    return cv2.cvtColor(array, cv2.COLOR_RGB2BGR)


def _layer_lines(page: pymupdf.Page) -> list[_Line]:
    zoom = _DPI / 72
    grouped: dict[tuple[int, int], list] = {}
    for word in page.get_text("words"):
        grouped.setdefault((word[5], word[6]), []).append(word)
    lines = []
    for words in grouped.values():
        rect = (
            int(min(w[0] for w in words) * zoom),
            int(min(w[1] for w in words) * zoom),
            int(max(w[2] for w in words) * zoom),
            int(max(w[3] for w in words) * zoom),
        )
        lines.append(_Line(" ".join(w[4] for w in words), rect))
    return lines


def _ocr_lines(boxes: Sequence[Box]) -> list[_Line]:
    """Group OCR boxes that share a row, so a typed line split in pieces is whole again."""
    rows: list[list[Box]] = []
    for box in sorted(boxes, key=lambda item: item.y):
        if rows and abs(rows[-1][-1].y - box.y) <= max(6, box.height // 2):
            rows[-1].append(box)
        else:
            rows.append([box])
    lines = []
    for row in rows:
        row.sort(key=lambda item: item.x)
        rect = (
            min(item.x - item.width // 2 for item in row),
            min(item.y - item.height // 2 for item in row),
            max(item.x + item.width // 2 for item in row),
            max(item.y + item.height // 2 for item in row),
        )
        lines.append(_Line(" ".join(item.text for item in row), rect))
    return lines


def _needs_ocr(page: pymupdf.Page) -> bool:
    """OCR scanned pages, pages with large pictures and pages drawn as shapes."""
    if len(page.get_text().strip()) < 300:
        return True
    area = abs(page.rect) or 1
    pictures = sum(abs(pymupdf.Rect(info["bbox"]) & page.rect) for info in page.get_image_info())
    return pictures / area > 0.06 or len(page.get_drawings()) > 600


def _is_text_invoice(page: pymupdf.Page) -> bool:
    """A national service invoice whose text layer is complete; OCR would add nothing.

    A barcode drawing on it still triggers OCR, and a large picture is not skipped.
    """
    text = page.get_text()
    area = abs(page.rect) or 1
    pictures = sum(abs(pymupdf.Rect(info["bbox"]) & page.rect) for info in page.get_image_info())
    return len(text.strip()) >= 300 and "danfse" in _squeeze(text) and pictures / area <= 0.2


def _lies_sideways(boxes: Sequence[Box]) -> bool:
    """A page scanned on its side yields mostly tall, narrow text boxes."""
    tall = sum(box.height > box.width * 1.5 for box in boxes)
    return bool(boxes) and tall / len(boxes) > 0.4


def _upright_signals(image: np.ndarray, lines: list[_Line], *, scanned: bool) -> tuple[list[_Signal], bool]:
    """Signals of one orientation; also tells whether the page looks turned."""
    barcode = find_barcode(image)
    sideways = False
    codes = _read_barcodes(image)
    solved = any(line_from_barcode(code) for code in codes)  # a valid slip needs no OCR
    if (scanned or barcode is not None) and not solved:
        boxes = read_text(image)
        sideways = _lies_sideways(boxes)
        lines = lines + _ocr_lines(boxes)
    signals = _text_signals(lines)
    for code in codes:
        where = [barcode] if barcode is not None else []
        if code[0] == "8":
            signals.append(_Signal(GUIA, "código de barras de guia ou conta", where))
            continue
        typed = line_from_barcode(code)
        if typed is not None:
            signals.append(_Signal(BOLETO, "linha digitável de boleto (lida do código de barras)", where, typed))
    for rect in _pix_qr(image):
        signals.append(_Signal(PIX, "QR Code de Pix", [rect]))
    if barcode is not None and not any(item.kind in (BOLETO, GUIA) for item in signals):
        text = _squeeze(" ".join(line.text for line in lines))
        # Product invoices (DANFE) carry their access key as a barcode.
        if "danfe" not in text and "chavedeacesso" not in text:
            signals.append(_Signal(DUVIDA, "desenho de código de barras sem linha digitável legível", [barcode]))
    return signals, sideways


def _nfse_page(page: pymupdf.Page) -> bool:
    """A service invoice (national or São Paulo), told by its header only.

    A text layer is read for free; a scanned page costs one OCR of its top strip.
    """
    text = page.get_text()
    if text.strip():
        return len(text.strip()) >= 300 and kind_of(text) is not None
    return kind_of(read_strip(page, 0.0, 0.22)) is not None


def _nfse_signals(page: pymupdf.Page) -> list[tuple[np.ndarray, list[_Signal]]]:
    """Slips on a service invoice: its text only, with no barcode search and no turning."""
    if page.get_text().strip():
        lines, image = _layer_lines(page), None
    else:
        image = _render(page)
        lines = _ocr_lines(read_boxes(image))
    signals = _text_signals(lines)
    if signals and image is None:
        image = _render(page)
    return [(image, signals)]


def _page_signals(page: pymupdf.Page) -> list[tuple[np.ndarray, list[_Signal]]]:
    """Check the page as it is and, when it looks turned, rotated too."""
    if _nfse_page(page):
        return _nfse_signals(page)
    image = _render(page)
    scanned = _needs_ocr(page) and not _is_text_invoice(page)
    signals, sideways = _upright_signals(image, _layer_lines(page), scanned=scanned)
    results = [(image, signals)]
    if any(item.kind in (BOLETO, GUIA) and "linha digitável" in item.reason for item in signals):
        return results
    turns = []
    if sideways or find_barcode(cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)) is not None:
        turns = [cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE]
    elif scanned and signals:
        turns = [cv2.ROTATE_180]
    for turn in turns:
        turned = cv2.rotate(image, turn)
        found, _ = _upright_signals(turned, [], scanned=scanned)
        results.append((turned, found))
    return results


def _save_evidence(image: np.ndarray, signals: Sequence[_Signal], folder: Path, stem: str) -> str:
    marked = image.copy()
    for signal in signals:
        for left, top, right, bottom in signal.rects:
            cv2.rectangle(marked, (left - 6, top - 6), (right + 6, bottom + 6), (0, 0, 255), 4)
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w\- .]", "_", stem)[:80]
    target = folder / f"{safe}.png"
    cv2.imencode(".png", marked)[1].tofile(target)
    return f"{folder.name}/{target.name}"


# --- files ------------------------------------------------------------------


def _scan_document(data: bytes, extension: str, name: str, evidence: Path) -> list[Finding]:
    findings: list[Finding] = []
    with pymupdf.open(stream=data, filetype=extension.lstrip(".")) as document:
        if document.needs_pass:
            return [Finding(NAO_VERIFICADO, name, None, "arquivo protegido por senha")]
        if extension != ".pdf":
            document = pymupdf.open(stream=document.convert_to_pdf(), filetype="pdf")
        else:
            for index in range(document.embfile_count()):
                inner = document.embfile_info(index).get("filename") or f"embutido_{index}"
                findings += _scan_bytes(document.embfile_get(index), f"{name} > {inner}", evidence, 1)
        if document.page_count == 0:
            return findings + [Finding(NAO_VERIFICADO, name, None, "arquivo sem páginas")]
        for number, page in enumerate(document, start=1):
            seen = set()
            for turn, (image, signals) in enumerate(_page_signals(page)):
                new = [item for item in signals if (item.kind, item.reason, item.line) not in seen]
                if not new:
                    continue
                suffix = f"_giro{turn}" if turn else ""
                shot = _save_evidence(image, signals, evidence, f"{Path(name).name}_p{number}{suffix}")
                for signal in new:
                    seen.add((signal.kind, signal.reason, signal.line))
                    findings.append(Finding(signal.kind, name, number, signal.reason, shot, signal.line))
    return findings


def _from_text(text: str, name: str) -> list[Finding]:
    lines = [_Line(line) for line in text.splitlines()]
    return [Finding(signal.kind, name, None, signal.reason, line=signal.line) for signal in _text_signals(lines)]


def _scan_xml(data: bytes, name: str) -> list[Finding]:
    root = ElementTree.fromstring(data)
    texts = []
    findings = []
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        value = (node.text or "").strip()
        texts.append(value)
        if tag == "tPag" and value == "15":
            findings.append(Finding(BOLETO, name, None, "XML informa pagamento por boleto"))
        elif tag == "dup":
            findings.append(Finding(BOLETO, name, None, "XML traz duplicata de cobrança"))
    return findings[:1] + _from_text("\n".join(texts), name)


def _scan_office(data: bytes, name: str, evidence: Path, depth: int) -> list[Finding]:
    findings: list[Finding] = []
    paragraphs = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            lower = entry.filename.casefold()
            if entry.file_size > _MAX_ENTRY_BYTES:
                findings.append(Finding(NAO_VERIFICADO, name, None, "conteúdo grande demais"))
            elif "/media/" in lower or "/embeddings/" in lower:
                inner = f"{name} > {Path(entry.filename).name}"
                findings += _scan_bytes(archive.read(entry), inner, evidence, depth + 1)
            elif lower.endswith(".xml"):
                xml = archive.read(entry).decode("utf-8", errors="ignore")
                # Paragraph and cell ends become line breaks; other tags just vanish.
                xml = re.sub(r"</(w:p|si|row|a:p)>", "\n", xml)
                paragraphs.append(re.sub(r"<[^>]+>", "", xml))
    return findings + _from_text("\n".join(paragraphs), name)


def _scan_zip(data: bytes, name: str, evidence: Path, depth: int) -> list[Finding]:
    findings: list[Finding] = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            inner = f"{name} > {Path(entry.filename).name}"
            if entry.flag_bits & 0x1:
                findings.append(Finding(NAO_VERIFICADO, inner, None, "arquivo protegido por senha"))
            elif entry.file_size > _MAX_ENTRY_BYTES:
                findings.append(Finding(NAO_VERIFICADO, inner, None, "arquivo grande demais"))
            else:
                findings += _scan_bytes(archive.read(entry), inner, evidence, depth + 1)
    return findings


def _scan_bytes(data: bytes, name: str, evidence: Path, depth: int) -> list[Finding]:
    extension = Path(name).suffix.casefold()
    if data.startswith(b"%PDF"):
        extension = ".pdf"
    try:
        if depth > _MAX_NESTING:
            return [Finding(NAO_VERIFICADO, name, None, "arquivos aninhados demais")]
        if extension == ".pdf" or extension in _IMAGE_TYPES:
            return _scan_document(data, extension, name, evidence)
        if extension == ".xml":
            return _scan_xml(data, name)
        if extension in _OFFICE_TYPES:
            return _scan_office(data, name, evidence, depth)
        if extension == ".zip":
            return _scan_zip(data, name, evidence, depth)
        if extension in _TEXT_TYPES:
            return _from_text(data.decode("utf-8", errors="replace"), name)
        return [Finding(NAO_VERIFICADO, name, None, f"formato não verificado ({extension or 'sem extensão'})")]
    except Exception as exc:
        return [Finding(NAO_VERIFICADO, name, None, f"não consegui abrir ({exc.__class__.__name__})")]


def scan_file(path: Path, evidence_dir: Path) -> list[Finding]:
    """Return every payment slip, doubt or unreadable content found in this file."""
    findings = []
    if "boleto" in _squeeze(path.stem):
        findings.append(Finding(BOLETO, path.name, None, NAMED_SLIP))
    try:
        data = path.read_bytes()
    except OSError:
        return findings + [Finding(NAO_VERIFICADO, path.name, None, "não consegui ler o arquivo")]
    digest = hashlib.sha256(f"{_CACHE_VERSION}|{path.name}|".encode() + data).hexdigest()
    remembered = evidence_dir / f"{digest}.json"
    try:
        saved = json.loads(remembered.read_text(encoding="utf-8"))
        return findings + [Finding(**item) for item in saved]
    except (OSError, ValueError, TypeError):
        pass
    found = _scan_bytes(data, path.name, evidence_dir, 0)
    if not any(item.kind == NAO_VERIFICADO for item in found):
        evidence_dir.mkdir(parents=True, exist_ok=True)
        remembered.write_text(json.dumps([asdict(item) for item in found]), encoding="utf-8")
    return findings + found
