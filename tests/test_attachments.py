from mega_rpa.adapters.mega import invoices
from mega_rpa.adapters.mega.vision import Box


def box(text: str, left: int, right: int, y: int) -> Box:
    return Box(text, (left + right) // 2, y, right - left, 12)


HEADER = box("Origem anexo", 315, 392, 263)
COLUMN = box("Descrição", 532, 588, 263)
FILES = box("Nome arquivo", 789, 865, 263)
NAME = "NFES 111 Fiscomania.pdf"


def grid(*rows):
    return [HEADER, COLUMN, FILES, *rows]


def test_description_merged_with_origin_is_found():
    merged = box("Notas Fiscais - Contrato de Empreiteirc nf", 315, 545, 283)
    rows = invoices.attachment_rows(grid(merged, box(NAME, 789, 927, 283)), HEADER, COLUMN, FILES)
    assert invoices.has_description(rows, "nf")


def test_row_without_description_is_not_described():
    origin = box("Notas Fiscais - Contrato de Empreiteirc", 315, 528, 283)
    rows = invoices.attachment_rows(grid(origin, box(NAME, 789, 927, 283)), HEADER, COLUMN, FILES)
    assert not invoices.has_description(rows, "nf")
    target = invoices.row_to_describe(rows, NAME)
    assert target is not None and target.y == 283


def test_description_read_apart_from_origin():
    rows = invoices.attachment_rows(
        grid(
            box("Notas Fiscais - Contrato de Empreiteirc", 315, 528, 283),
            box("nf", 533, 545, 283),
            box(NAME, 789, 927, 283),
        ),
        HEADER, COLUMN, FILES,
    )
    assert invoices.has_description(rows, "nf")
    assert invoices.row_to_describe(rows, NAME) is None


def test_retry_finds_the_inserted_row_and_ignores_the_other_file():
    other = "E-mail solicitação Eduardo - NFES 111 Fiscomania.pdf"
    rows = invoices.attachment_rows(
        grid(
            box("Notas Fiscais - Contrato de Empreiteirc", 315, 528, 283),
            box(NAME, 789, 927, 283),
            box("Notas Fiscais - Contrato de Empreiteirc", 315, 528, 303),
            box(other, 789, 1000, 303),
        ),
        HEADER, COLUMN, FILES,
    )
    assert invoices.row_to_describe(rows, NAME).y == 283
    assert invoices.row_to_describe(rows, other).y == 303


def test_wildcard_name_replaces_accents_only():
    assert invoices.wildcard_name("Boleto Bancário - NFES 11455.pdf") == "Boleto Banc?rio - NFES 11455.pdf"
    assert invoices.wildcard_name(NAME) == NAME


def test_unreadable_row_is_still_the_row_to_describe():
    rows = invoices.attachment_rows(
        grid(box("Notas Fiscais - Contrato de Empreiteirc", 315, 528, 283)), HEADER, COLUMN, FILES
    )
    assert invoices.row_to_describe(rows, "Boleto Bancário - NFES 11455.pdf").y == 283


def test_appropriation_confirm_needs_fechar_beside_confirmar():
    title = box("Apropriação de Movimentos [SPE 08 BUTANTA/SP]", 205, 700, 69)
    confirm = box("Confirmar", 1018, 1073, 660)
    close = box("Fechar", 1115, 1150, 660)
    assert invoices.appropriation_confirm([title, confirm, close]) is confirm
    assert invoices.appropriation_confirm([title, confirm]) is None
    assert invoices.appropriation_confirm([confirm, close]) is None


def test_measurement_value_drops_neighbour_column_text():
    from mega_rpa.adapters.mega import follow_up

    assert follow_up._first(follow_up._MONEY, "650,00 Lib") == "650,00"
    assert follow_up._first(follow_up._MONEY, "650,00Lib") == "650,00"
    assert follow_up._first(follow_up._MONEY, "1.050,00") == "1.050,00"
    assert follow_up._first(follow_up._DATE, "20/12/2026 Lib") == "20/12/2026"
    assert follow_up._first(follow_up._MONEY, "abc") == "abc"


def test_customer_alias_maps_legal_name_to_spe():
    from mega_rpa.adapters.mega import forms

    aliases = (("SEQ18 EMPREENDIMENTOS IMOBILIARIOS", "PARQUE RHODES"),)
    name = forms.customer_in_mega("SEQ18 EMPREENDIMENTOS IMOBILIARIOS LTDA.", aliases)
    assert name == "PARQUE RHODES"
    title = "Medições [SPE10-VILA MADALENA/SP I PARQUE RHODES EMPREENDIMENTO IMOBILIARIO LTDA - Dez/2026]"
    assert forms.same_branch(title, name)
    assert not forms.same_branch(title, "SEQ18 EMPREENDIMENTOS IMOBILIARIOS LTDA.")
    other = "Medições [SPE 08 BUTANTA/SP PARQUE CANDIA EMPREENDIMENTO IMOBILIARIO LTDA]"
    assert not forms.same_branch(other, name)
    assert forms.customer_in_mega("SPE 08 BUTANTA/SP PARQUE CANDIA", aliases) == "SPE 08 BUTANTA/SP PARQUE CANDIA"


def test_pasted_tokens_ignore_accents_and_dash():
    from mega_rpa.adapters.mega.invoices import pasted_tokens, text_pasted

    text = "CONTRATO 6568 – DCM\n\nFECHAMENTO COM TELA\n\nChave PIX CNPJ: 68.714.937/0001-62\nVencimento: 14/12/2026."
    tokens = pasted_tokens(text)
    assert "contrato" in tokens and "6568" in tokens
    assert text_pasted("CONTRATO 6568 DCM FECHAMENTO COM TELA Chave PIX", tokens)
    assert not text_pasted("Obs. Financeira", tokens)


def test_empty_attachment_grid_has_no_rows():
    from mega_rpa.adapters.mega import invoices

    assert invoices.row_to_describe([], "a.pdf") is None


def test_truncated_customer_and_title_still_match():
    from mega_rpa.adapters.mega.forms import same_branch

    title = "S Medições [SPE 06 INDAIATUBA PARQUE SANTORINI EMPREENDIMENTO IMOBI"
    assert same_branch(title, "SPE 06 INDAIATUBA PARQUE SANTORINI EMPREENDIMENTO IMOBILIARI")
    assert not same_branch(title, "SPE 01 PAULINIA PARQUE ATENAS EMPREENDIMENTO IMOBILIARIO")


def test_row_has_ink_and_count_rows():
    import numpy as np
    from mega_rpa.adapters.mega import invoices

    image = np.full((768, 1360, 3), 255, np.uint8)
    assert invoices.count_rows(image) == 0
    image[invoices.row_y(0) - 3 : invoices.row_y(0) + 3, 400:700] = 40  # text of row 0
    image[invoices.row_y(1) - 8 : invoices.row_y(1) + 9, 310:1050] = (250, 225, 200)  # selected row
    assert invoices.count_rows(image) == 2
    assert invoices.row_y(2) == 283 + 19 * 2


def test_read_result_answers():
    from mega_rpa.adapters.mega import payment
    from mega_rpa.adapters.mega.vision import Box

    assert payment._answer([Box("Hierarquia Operacional", 600, 300, 200, 16)]) == "hierarquia"
    assert payment._answer([Box("Exportar Nota Fiscal", 600, 85, 200, 16)]) is None


def test_export_order_invoice_then_slip_then_rest():
    from mega_rpa.adapters.mega.follow_up import Attachment, export_rank

    items = [
        Attachment("Notas Fiscais", "Memória de Cálculo - 6568.pdf", 0, 0),
        Attachment("Notas Fiscais", "Boleto - NFES 11706 - Inmeta Santorini.pdf", 0, 0),
        Attachment("Notas Fiscais", "NFES 11706 - Inmeta Santorini.pdf", 0, 0),
        Attachment("Notas Fiscais", "Fatura - NFES 11706 - Inmeta Santorini.pdf", 0, 0),
    ]
    ordered = sorted((i for i in items if export_rank(i) < 2), key=export_rank)
    assert [i.nome.split(" -")[0] for i in ordered] == ["NFES 11706", "Boleto"]
    assert export_rank(items[0]) == 2


def test_pdf_with_more_than_two_pages_is_ignored(tmp_path=None):
    import tempfile
    from pathlib import Path

    import pymupdf

    from mega_rpa.documents.review import too_long

    folder = Path(tempfile.mkdtemp())
    for pages in (2, 3):
        document = pymupdf.open()
        for _ in range(pages):
            document.new_page()
        document.save(folder / f"{pages}.pdf")
    assert too_long(folder / "2.pdf") is None
    assert too_long(folder / "3.pdf") == 3
    assert too_long(folder / "x.xml") is None
