"""Testes unitarios do baseline por palavras-chave (KeywordAnalyzer)."""

from __future__ import annotations

from privacylens.adapters.fake_client import FakeFetcher
from privacylens.adapters.keyword_analyzer import KeywordAnalyzer
from privacylens.application.analyzer import AnalisadorService
from privacylens.domain.models import Categoria, SituacaoCategoria
from privacylens.ports.llm import LLMClient


def test_keyword_analyzer_implementa_llm_client_e_gera_citacoes_ancoradas(
    categorias_padrao: list[Categoria],
    texto_politica_exemplo: str,
) -> None:
    baseline = KeywordAnalyzer(categorias=categorias_padrao)
    assert isinstance(baseline, LLMClient)

    servico = AnalisadorService(
        llm=baseline,
        fetcher=FakeFetcher(""),
        categorias=categorias_padrao,
        abordagem="keyword",
    )
    relatorio = servico.analisar_texto(texto_politica_exemplo)

    assert len(relatorio.achados) >= 2
    assert all(a.ancorado is True for a in relatorio.achados)
    assert relatorio.metadados.abordagem == "keyword"
    situacoes = {s.categoria_id: s.situacao for s in relatorio.situacao_categorias}
    assert situacoes["compartilhamento_dados_terceiros"] == SituacaoCategoria.ENCONTRADA
    assert situacoes["concessao_direitos_conteudo"] == SituacaoCategoria.ENCONTRADA
