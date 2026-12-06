"""Testes unitarios da checagem de ancoragem literal."""

from __future__ import annotations

from privacylens.domain.grounding import aplicar_ancoragem, normalizar_espacos, verificar_ancoragem
from privacylens.domain.models import Achado


def test_normalizar_espacos_e_quebras_de_linha() -> None:
    bruto = "Linha   um\r\n\tlinha\u00a0dois\n\n   fim  "
    assert normalizar_espacos(bruto) == "Linha um linha dois fim"


def test_verificar_ancoragem_encontra_trecho_com_espacos_e_quebras_diferentes() -> None:
    documento = (
        "Clausula 2: A empresa podera compartilhar dados\n"
        "pessoais   com parceiros comerciais e anunciantes."
    )
    trecho = "A empresa podera compartilhar dados pessoais com parceiros comerciais e anunciantes."
    assert verificar_ancoragem(trecho, documento) is True


def test_verificar_ancoragem_normaliza_aspas_tipograficas() -> None:
    documento = "Uso chamado de “perfil comercial” pela plataforma."
    trecho = 'Uso chamado de "perfil comercial" pela plataforma.'
    assert verificar_ancoragem(trecho, documento) is True


def test_verificar_ancoragem_rejeita_trecho_inventado_ou_vazio() -> None:
    documento = "Nao vendemos seus dados pessoais a terceiros."
    assert verificar_ancoragem("Vendemos seus dados a qualquer empresa.", documento) is False
    assert verificar_ancoragem("   ", documento) is False
    assert verificar_ancoragem("dados", "ab") is False


def test_aplicar_ancoragem_sinaliza_trecho_nao_localizado() -> None:
    documento = "Texto real com compartilhamento de dados com terceiros."
    achados = [
        Achado(
            categoria_id="compartilhamento_dados_terceiros",
            categoria_nome="Compartilhamento",
            trecho_original="compartilhamento de dados com terceiros",
            explicacao="Explica o compartilhamento.",
        ),
        Achado(
            categoria_id="alteracao_unilateral_condicoes",
            categoria_nome="Alteracao",
            trecho_original="Trecho completamente inventado pelo modelo.",
            explicacao="Explica alteracao inexistente.",
        ),
    ]

    verificados = aplicar_ancoragem(achados, documento)
    assert verificados[0].ancorado is True
    assert verificados[0].observacao_limitacao is None
    assert verificados[1].ancorado is False
    assert verificados[1].observacao_limitacao is not None
    assert "não foi localizado" in verificados[1].observacao_limitacao.lower()
