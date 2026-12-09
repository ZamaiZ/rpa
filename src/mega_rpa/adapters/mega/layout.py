"""Seed of the fixed Mega click targets, canvas 1360x768, versioned with the code.

The Mega layout does not change, so these points are clicked without reading the screen.
`.local/coords.local.json` (learned per machine) still wins when it has the same target;
this table is what a fresh machine starts from. Measured on the screenshots of
`.local/lancar/*/acoes` (09/12/2026). Add a target here when a run lists it as learned
by vision ("Aprendidos por visão").
"""

from __future__ import annotations


SEED: dict[str, dict[str, tuple[int, int]]] = {
    "1360x768": {
        "anexos_botao": (292, 658),
        "anexos_confirmar": (920, 570),
        "anexos_inserir": (820, 189),
        "apropriacao_confirmar": (1038, 660),
        "export_sim": (702, 428),
        "linha_1": (264, 379),
        "linha_2": (325, 379),
        "linha_3": (397, 379),
        "linha_4": (460, 379),
        "linha_5": (534, 379),
        "linha_6": (598, 379),
        "linha_7": (650, 379),
        "linha_8": (722, 379),
        "obs_texto": (412, 182),
        "aba_contratos": (111, 75),
        "aba_documento": (257, 100),
        "aba_documentos": (328, 76),
        "aba_itens": (354, 99),
        "aba_medicoes": (318, 75),
        "justificativa_texto": (937, 259),
        "nota_nr_documento": (369, 363),
        "cancelar": (1019, 569),
        "data_competencia": (1020, 468),
        "data_emissao": (1024, 441),
        "data_entrada": (615, 441),
        "data_fim": (253, 424),
        "data_inicio": (253, 402),
        "dt_pagamento": (273, 379),
        "favoritos": (32, 258),
        "filtrar": (114, 457),
        "liberada": (372, 333),
        "lupa_busca": (80, 34),
        "mega_autenticar": (1110, 493),
        "mega_senha": (1018, 446),
        "mega_user": (1023, 399),
        "remoteapp_megaerp": (74, 399),
        "salvar_nova_pasta": (830, 312),
        "salvar_rede": (746, 491),
        "salvar_salvar": (1191, 669),
        "salvar_tsclient": (937, 378),
        "salvar_webfile": (967, 351),
        "situacao": (365, 283),
        "tab_notas": (504, 511),
    },
}
