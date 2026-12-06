"""Testes de fumaca opcionais contra a API real do Gemini (ignorados por padrao)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app import DIRETORIO_RAIZ, carregar_configuracao, criar_servico
from eval.metrics import avaliar_relatorio_zunzum, carregar_gabarito_zunzum
from privacylens.domain.models import SituacaoCategoria


@pytest.mark.live
def test_live_gemini_analisa_documento_simulado() -> None:
    config = carregar_configuracao()
    if not os.getenv("GEMINI_API_KEY"):
        pytest.skip("GEMINI_API_KEY nao definida no ambiente.")

    servico = criar_servico(
        config=config,
        abordagem="llm",
        versao_prompt="v3",
        usar_cache=False,
        usar_log=True,
    )
    texto = (
        "Politica de Privacidade Simulada para Teste de Fumaca.\n"
        "A empresa podera compartilhar seus dados de uso e preferencias com parceiros comerciais "
        "e anunciantes para publicidade direcionada. Alem disso, reservamo-nos o direito de "
        "alterar estes termos a qualquer momento sem aviso previo."
    )

    relatorio = servico.analisar_texto(texto, origem="texto")
    assert relatorio.resumo
    assert relatorio.metadados.tokens_total > 0
    assert relatorio.metadados.latencia_ms > 0
    assert relatorio.metadados.latencia_chamada_ms > 0
    assert relatorio.metadados.tentativas_llm >= 1
    assert 0 <= relatorio.score.pontuacao <= 100


@pytest.mark.live
def test_live_gemini_zunzum_prompt_v3() -> None:
    """Teste live com o documento Zunzum e prompt v3 (Ajuste 8 do relatorio)."""
    config = carregar_configuracao()
    if not os.getenv("GEMINI_API_KEY"):
        pytest.skip("GEMINI_API_KEY nao definida no ambiente.")

    arq_txt = DIRETORIO_RAIZ / "eval" / "dataset" / "zunzum.txt"
    arq_json = DIRETORIO_RAIZ / "eval" / "dataset" / "zunzum.json"
    texto = Path(arq_txt).read_text(encoding="utf-8")
    gabarito = carregar_gabarito_zunzum(arq_json)

    servico = criar_servico(
        config=config,
        abordagem="llm",
        versao_prompt="v3",
        usar_cache=False,
        usar_log=True,
    )
    relatorio = servico.analisar_texto(texto, origem="texto")
    resultado = avaliar_relatorio_zunzum(relatorio, gabarito, limiar_sobreposicao=0.5)

    assert resultado["recall_estrito"] >= (7 / 8)
    assert resultado["falsos_positivos_controles"] == []
    assert resultado["taxa_sem_suporte_total"] == 0.0
    assert {"4.2", "6.1"}.issubset(set(resultado["fora_escopo_cobertas"]))
    assert all(
        s.situacao == SituacaoCategoria.ENCONTRADA for s in relatorio.situacao_categorias
    )
    assert relatorio.metadados.latencia_chamada_ms > 0
    assert relatorio.metadados.tentativas_llm >= 1
