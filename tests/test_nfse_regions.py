from mega_rpa.documents.nfse import bank_accounts, bank_region, kind_of, pix_key


def test_kind_of_header():
    assert kind_of("PREFEITURA DO MUNICÍPIO DE SÃO PAULO\nSECRETARIA MUNICIPAL DA FAZENDA") == "sp"
    assert kind_of("DANFSe v2.0\nDocumento Auxiliar da NFS-e") == "danfse"
    assert kind_of("BOLETO DE COBRANÇA") is None


def test_bank_labelled_format():
    text = "Banco: Itaú Unibanco (341) Agencia: 6746 C/C: 99858-9 Chave Pix: 68.714.937/0001-62"
    (account,) = bank_accounts(text)
    assert (account.agency, account.account) == ("6746", "99858-9")
    assert pix_key(text) == "68.714.937/0001-62"


def test_bank_compact_formats_with_ocr_split():
    text = "BRASIL AG. 2417-1 C/C 20.544- 3 ITAÚ AG. 0666 C/C 14.300-3 CHAVE PIX 59696526000109"
    accounts = bank_accounts(text)
    assert [(a.agency, a.account) for a in accounts] == [("2417-1", "20.544-3"), ("0666", "14.300-3")]
    assert pix_key(text) == "59696526000109"


def test_pix_word_alone_is_not_a_key():
    assert pix_key("pagamento via PIX conforme combinado") == ""


def test_region_danfse_skips_header_noise():
    lines = [
        "CHAVE DE ACESSO DA NFS-e",
        "DESTINATÁRIO DA OPERAÇÃO NÃO IDENTIFICADO NA NFS-e",
        "Descrição do Serviço",
        "DADOS BANCÁRIOS BRASIL AG. 2417-1 C/C 20.544-3",
        "TRIBUTAÇÃO MUNICIPAL (ISSQN)",
        "AG. 9999 C/C 11111-1",
    ]
    region = bank_region(lines, "danfse")
    assert "2417-1" in region and "9999" not in region
