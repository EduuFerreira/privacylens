"""Testes unitarios do AnalisadorService com FakeClient e FakeFetcher."""

from __future__ import annotations

import pytest

from privacylens.adapters.fake_client import FakeClient, FakeFetcher
from privacylens.application.analyzer import AnalisadorService
from privacylens.domain.models import (
    Categoria,
    DocumentoMuitoCurtoError,
    DocumentoMuitoLongoError,
    DocumentoVazioError,
    RespostaMalformadaError,
    SituacaoCategoria,
)


def test_analisar_texto_resposta_valida(
    categorias_padrao: list[Categoria],
    texto_politica_exemplo: str,
) -> None:
    resposta = {
        "resumo": "O servico compartilha dados com anunciantes e pede licenca ampla sobre conteudos.",
        "achados": [
            {
                "categoria_id": "compartilhamento_dados_terceiros",
                "trecho_original": (
                    "Podemos compartilhar seus dados pessoais com parceiros comerciais e anunciantes "
                    "para fins de publicidade direcionada."
                ),
                "explicacao": "Seus dados podem ser enviados a anunciantes.",
                "observacao_limitacao": None,
            }
        ],
        "observacoes_gerais": [],
    }
    servico = AnalisadorService(
        llm=FakeClient(resposta),
        fetcher=FakeFetcher(""),
        categorias=categorias_padrao,
    )

    relatorio = servico.analisar_texto(texto_politica_exemplo)
    assert len(relatorio.achados) == 1
    assert relatorio.achados[0].ancorado is True
    assert relatorio.score.pontuacao == 85
    situacoes = {s.categoria_id: s.situacao for s in relatorio.situacao_categorias}
    assert situacoes["compartilhamento_dados_terceiros"] == SituacaoCategoria.ENCONTRADA
    assert situacoes["alteracao_unilateral_condicoes"] == SituacaoCategoria.SEM_EVIDENCIA


def test_analisar_texto_faz_segunda_tentativa_em_json_malformado(
    categorias_padrao: list[Categoria],
    texto_politica_exemplo: str,
) -> None:
    fake = FakeClient(
        [
            "{json quebrado",
            {
                "resumo": "Resumo recuperado na segunda tentativa.",
                "achados": [],
                "observacoes_gerais": [],
            },
        ]
    )
    servico = AnalisadorService(llm=fake, fetcher=FakeFetcher(""), categorias=categorias_padrao)

    relatorio = servico.analisar_texto(texto_politica_exemplo)
    assert len(fake.chamadas) == 2
    assert relatorio.resumo == "Resumo recuperado na segunda tentativa."
    assert any("segunda tentativa" in a.lower() or "nova tentativa" in a.lower() for a in relatorio.avisos_uso)


def test_analisar_texto_falha_quando_erro_de_esquema_persiste(
    categorias_padrao: list[Categoria],
    texto_politica_exemplo: str,
) -> None:
    fake = FakeClient(["{invalido", {"campo_errado": 123}])
    servico = AnalisadorService(
        llm=fake,
        fetcher=FakeFetcher(""),
        categorias=categorias_padrao,
        max_tentativas_schema=2,
    )

    with pytest.raises(RespostaMalformadaError):
        servico.analisar_texto(texto_politica_exemplo)
    assert len(fake.chamadas) == 2


def test_analisar_texto_sinaliza_trecho_inventado(
    categorias_padrao: list[Categoria],
    texto_politica_exemplo: str,
) -> None:
    fake = FakeClient(
        {
            "resumo": "Resumo de teste.",
            "achados": [
                {
                    "categoria_id": "alteracao_unilateral_condicoes",
                    "trecho_original": "Este trecho nao existe em lugar nenhum do texto.",
                    "explicacao": "Explicacao de trecho alucinado.",
                    "observacao_limitacao": None,
                }
            ],
            "observacoes_gerais": [],
        }
    )
    servico = AnalisadorService(llm=fake, fetcher=FakeFetcher(""), categorias=categorias_padrao)

    relatorio = servico.analisar_texto(texto_politica_exemplo)
    assert len(relatorio.achados) == 1
    assert relatorio.achados[0].ancorado is False
    assert relatorio.score.pontuacao == 100
    assert any("não foram localizados literalmente" in a.lower() for a in relatorio.avisos_uso)
    situacoes = {s.categoria_id: s.situacao for s in relatorio.situacao_categorias}
    assert situacoes["alteracao_unilateral_condicoes"] == SituacaoCategoria.SEM_EVIDENCIA


def test_analisar_texto_ausencia_de_achados(
    categorias_padrao: list[Categoria],
    texto_politica_exemplo: str,
) -> None:
    fake = FakeClient({"resumo": "Sem riscos identificados.", "achados": [], "observacoes_gerais": []})
    servico = AnalisadorService(llm=fake, fetcher=FakeFetcher(""), categorias=categorias_padrao)

    relatorio = servico.analisar_texto(texto_politica_exemplo)
    assert relatorio.achados == []
    assert relatorio.score.pontuacao == 100
    assert all(s.situacao == SituacaoCategoria.SEM_EVIDENCIA for s in relatorio.situacao_categorias)


def test_analisar_texto_valida_vazio_curto_e_acima_do_limite() -> None:
    servico = AnalisadorService(
        llm=FakeClient({"resumo": "ok", "achados": [], "observacoes_gerais": []}),
        fetcher=FakeFetcher(""),
        min_caracteres=30,
        max_caracteres=100,
    )

    with pytest.raises(DocumentoVazioError):
        servico.analisar_texto("   \n  ")
    with pytest.raises(DocumentoMuitoCurtoError):
        servico.analisar_texto("Curto demais.")
    with pytest.raises(DocumentoMuitoLongoError):
        servico.analisar_texto("x" * 101)


def test_analisar_texto_processa_praticas_fora_escopo_sem_alterar_score(
    categorias_padrao: list[Categoria],
    texto_politica_exemplo: str,
) -> None:
    fake = FakeClient(
        {
            "resumo": "Documento possui praticas fora das tres categorias.",
            "achados": [],
            "praticas_fora_escopo": [
                {
                    "descricao": "Informa canal de contato para duvidas.",
                    "trecho_original": "Em caso de duvidas, escreva para privacidade@exemplo.com.",
                },
                {
                    "descricao": "Pratica inventada fora do texto.",
                    "trecho_original": "Clausula inventada que nao existe no documento.",
                },
            ],
            "observacoes_gerais": [],
        }
    )
    servico = AnalisadorService(llm=fake, fetcher=FakeFetcher(""), categorias=categorias_padrao)

    relatorio = servico.analisar_texto(texto_politica_exemplo)
    assert relatorio.score.pontuacao == 100
    assert len(relatorio.praticas_fora_escopo) == 2
    assert relatorio.praticas_fora_escopo[0].ancorado is True
    assert relatorio.praticas_fora_escopo[1].ancorado is False
    assert any("não foram localizados literalmente" in a.lower() for a in relatorio.avisos_uso)
