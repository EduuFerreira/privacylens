"""Testes unitarios dos modelos de dominio e validacao Pydantic."""

from __future__ import annotations

import json
import pytest
from pydantic import ValidationError

from privacylens.domain.models import (
    Achado,
    Categoria,
    MetadadosExecucao,
    Relatorio,
    RespostaAnaliseLLM,
    ScoreTransparencia,
    SituacaoCategoria,
    StatusCategoria,
)


def test_modelos_validos_e_serializacao_json() -> None:
    cat = Categoria(id="teste_cat", nome="Categoria Teste", descricao="Descricao")
    achado = Achado(
        categoria_id=cat.id,
        categoria_nome=cat.nome,
        trecho_original="Podemos compartilhar seus dados com terceiros.",
        explicacao="A empresa pode enviar seus dados para outras empresas.",
        ancorado=True,
    )
    relatorio = Relatorio(
        resumo="Resumo em linguagem simples.",
        achados=[achado],
        situacao_categorias=[
            StatusCategoria(
                categoria_id=cat.id,
                categoria_nome=cat.nome,
                situacao=SituacaoCategoria.ENCONTRADA,
                quantidade_achados=1,
            )
        ],
        score=ScoreTransparencia(pontuacao=85),
        avisos_uso=["Aviso informativo"],
        metadados=MetadadosExecucao(modelo="fake", versao_prompt="v1"),
    )

    dados = json.loads(relatorio.model_dump_json())
    assert dados["score"]["pontuacao"] == 85
    assert dados["achados"][0]["ancorado"] is True
    assert dados["situacao_categorias"][0]["situacao"] == "encontrada"


def test_resposta_llm_rejeita_campos_obrigatorios_ausentes() -> None:
    with pytest.raises(ValidationError):
        RespostaAnaliseLLM.model_validate({"achados": []})


def test_resposta_llm_aceita_praticas_fora_escopo_e_mantem_compatibilidade() -> None:
    sem_fora = RespostaAnaliseLLM.model_validate({"resumo": "Ok", "achados": []})
    assert sem_fora.praticas_fora_escopo == []

    com_fora = RespostaAnaliseLLM.model_validate(
        {
            "resumo": "Ok",
            "achados": [],
            "praticas_fora_escopo": [
                {
                    "descricao": "Retencao por prazo indeterminado.",
                    "trecho_original": "Mantemos seus dados por tempo indeterminado.",
                }
            ],
        }
    )
    assert len(com_fora.praticas_fora_escopo) == 1
    assert com_fora.praticas_fora_escopo[0].descricao == "Retencao por prazo indeterminado."


def test_metadados_execucao_inclui_novos_campos_de_telemetria() -> None:
    meta = MetadadosExecucao(
        modelo="gemini-3.8-flash",
        versao_prompt="v3",
        latencia_ms=1200.0,
        latencia_chamada_ms=950.0,
        tokens_entrada=500,
        tokens_saida=200,
        tokens_raciocinio=150,
        tokens_total=850,
        tentativas_llm=2,
        tempo_espera_segundos=0.25,
        nivel_raciocinio="LOW",
    )
    assert meta.tokens_raciocinio == 150
    assert meta.tentativas_llm == 2
    assert meta.latencia_chamada_ms == 950.0
    assert meta.nivel_raciocinio == "LOW"


def test_score_transparencia_respeita_limites_0_a_100() -> None:
    with pytest.raises(ValidationError):
        ScoreTransparencia(pontuacao=105)
    with pytest.raises(ValidationError):
        ScoreTransparencia(pontuacao=-1)
