from datetime import date
from decimal import Decimal

from mega_rpa.documents.boleto import decode_bank_line, line_from_barcode, valid_bank_line
from mega_rpa.documents.nfse import Hints, kind_of, parse_generic

# OCR of a municipal NFS-e (ABRASF layout): the title number is lost, the access key is read.
SAO_CRISTOVAO = """NOTA FISCAL DE SERVIÇOS ELETRÔNICA -
NFS-e
Emissão (Horário de Brasília)
03/12/2026 20:52:10
PRESTADOR DE SERVIÇOS
Razão Social
CONSTRUTOR DE VENDAS S.A
Nome Fantasia
CV CONSTRUTOR DE VENDAS
CPFICNPJ
11.224.696/0001-56
TOMADOR DE SERVIÇOS
Nome/Razão Social
REZENDE EPSON VITAL BRASIL SPE LTDA
CPF/CNPJ
44.464.567/0001-94
SERVIÇO PRESTADO
DESCRIÇÃO DOS SERVIÇOS
TRIBUTOS FEDERAIS
INSS (R$)
IR (R$)
PIS Próprio (R$)
COFINS Próprio (R$)
PIS/COFINS/CSLL Retido (R$)
Outras Retenções (R$)
0,00
0,00
1,70
7,83
0,00
0,00
VALORES
Valor dos Serviços (R$)
ISS Retido (R$)
261,11
0,00
0,00
0,00
261,11
2,00
5,22
B.c. do IBS/CBS (R$)
255,89
0,26
2,30
261,11
261,11
OUTRAS INFORMAÇÕES
Chave de Acesso da NFS-e Nacional: 28067011211224696000156202600003417626120015726040
"""

LINE = "23792657012633700005806000225802316680000026111"
CODE = "23793166800000261112657026337000050600022580"


def test_generic_header_is_recognised():
    assert kind_of(SAO_CRISTOVAO) == "generic"
    assert kind_of("BOLETO DE COBRANÇA") is None


def test_generic_reads_municipal_invoice():
    invoice = parse_generic(SAO_CRISTOVAO, Hints(Decimal("261.11")))
    assert invoice is not None
    assert invoice.number == "34176"
    assert invoice.issued_on == date(2026, 12, 3)
    assert (invoice.provider_id, invoice.customer_id) == ("11224696000156", "44464567000194")
    assert invoice.customer_name == "REZENDE EPSON VITAL BRASIL SPE LTDA"
    assert invoice.amount == Decimal("261.11")
    assert invoice.retentions == {}
    assert invoice.uncertain == ()


def test_generic_flags_amount_not_confirmed():
    invoice = parse_generic(SAO_CRISTOVAO, Hints(Decimal("999.00")))
    assert invoice is not None and "valor" in invoice.uncertain


def test_generic_uses_file_name_when_number_is_unreadable():
    text = SAO_CRISTOVAO.replace("Chave de Acesso da NFS-e Nacional:", "Chave:")
    invoice = parse_generic(text, Hints(Decimal("261.11"), ("NFES 34176 - CV.pdf",)))
    assert invoice is not None and invoice.number == "34176" and "número" in invoice.uncertain


def test_barcode_becomes_valid_typed_line():
    assert line_from_barcode(CODE) == LINE
    assert valid_bank_line(LINE)
    assert decode_bank_line(LINE, date(2026, 12, 11)) == (Decimal("261.11"), date(2026, 12, 22))


def test_barcode_with_wrong_check_digit_is_refused():
    assert line_from_barcode(CODE[:4] + "4" + CODE[5:]) is None
    assert line_from_barcode(CODE[:-1]) is None


# -- release justification: several item rows ------------------------------------------------
from types import SimpleNamespace

from mega_rpa.adapters.mega.measurements import item_rows, pick_justification


def test_pick_first_that_cites_the_invoice():
    candidates = [("", set()), ("NFES: 999", {999}), ("NFES: 34176", {34176}), ("NFES: 34176", {34176})]
    index, reasons = pick_justification(candidates, 34176)
    assert index == 2
    assert len(reasons) == 2 and "vazia" in reasons[0] and "999" in reasons[1]


def test_pick_none_when_nothing_cites_the_invoice():
    index, reasons = pick_justification([("texto sem nota", set()), ("", set())], 34176)
    assert index is None and len(reasons) == 2


def test_pick_waived_takes_first_text():
    assert pick_justification([("", set()), ("qualquer", {1})], 34176, any_text=True)[0] == 1


def test_item_rows_reads_seq_column():
    box = lambda text, x, y: SimpleNamespace(text=text, x=x, y=y)
    header = box("Seq.", 112, 231)
    boxes = [header, box("1", 40, 252), box("1", 167, 252), box("10355", 220, 252),
             box("2", 167, 272), box("0,0100", 800, 272), box("Valor", 880, 231)]
    rows = item_rows(boxes, header)
    assert [(r.x, r.y) for r in rows] == [(167, 252), (167, 272)]
