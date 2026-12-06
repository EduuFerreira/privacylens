"""Testes de integracao do pipeline completo sem internet."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import httpx

from app import (
    DIRETORIO_RAIZ,
    carregar_categorias,
    carregar_configuracao,
    carregar_pesos_score,
    criar_prompt_builder,
    criar_servico,
)
from privacylens.adapters.cached_client import CachedClient
from privacylens.adapters.fake_client import FakeClient, FakeFetcher
from privacylens.adapters.logging_client import LoggingClient
from privacylens.adapters.web_fetcher import WebFetcher
from privacylens.application.analyzer import AnalisadorService
from privacylens.domain.models import SituacaoCategoria
from tests.conftest import FIXTURES_DIR


def test_pipeline_completo_com_cache_e_log(tmp_path: Path, texto_politica_exemplo: str) -> None:
    resposta_fixa = {
        "resumo": "Politica permite compartilhamento comercial e uso amplo de conteudo.",
        "achados": [
            {
                "categoria_id": "compartilhamento_dados_terceiros",
                "trecho_original": (
                    "Podemos compartilhar seus dados pessoais com parceiros comerciais e anunciantes "
                    "para fins de publicidade direcionada."
                ),
                "explicacao": "Dados enviados para parceiros e anunciantes.",
                "observacao_limitacao": None,
            }
        ],
        "observacoes_gerais": [],
    }
    fake = FakeClient(resposta_fixa, modelo="modelo-teste", tokens_entrada=200, tokens_saida=50)
    cached = CachedClient(
        inner=fake,
        cache_dir=tmp_path / "cache",
        modelo="modelo-teste",
        versao_prompt="v2",
        habilitado=True,
    )
    log_path = tmp_path / "logs" / "execucoes.jsonl"
    logged = LoggingClient(inner=cached, log_path=log_path, versao_prompt="v2")

    categorias = carregar_categorias()
    config = carregar_configuracao()
    pesos = carregar_pesos_score()
    prompt_builder = criar_prompt_builder(config, categorias, versao_prompt="v2")

    servico = AnalisadorService(
        llm=logged,
        fetcher=FakeFetcher(texto_politica_exemplo),
        prompt_builder=prompt_builder,
        categorias=categorias,
        config_pesos=pesos,
    )

    rel1 = servico.analisar_url("https://exemplo.com/politica")
    rel2 = servico.analisar_texto(texto_politica_exemplo)

    assert len(fake.chamadas) == 1
    assert rel1.metadados.em_cache is False
    assert rel1.metadados.tokens_total == 250
    assert rel2.metadados.em_cache is True
    assert rel2.metadados.tokens_total == 0
    assert rel1.score.pontuacao == 85

    linhas_log = [json.loads(l) for l in log_path.read_text(encoding="utf-8").splitlines()]
    assert len(linhas_log) == 2
    assert linhas_log[0]["em_cache"] is False
    assert linhas_log[0]["tentativas_llm"] == 1
    assert "latencia_chamada_ms" in linhas_log[0]
    assert "tokens_raciocinio" in linhas_log[0]
    assert linhas_log[1]["em_cache"] is True
    assert linhas_log[1]["tentativas_llm"] == 0


def test_cached_client_diferencia_versao_de_prompt_e_modelo(
    tmp_path: Path, texto_politica_exemplo: str
) -> None:
    fake = FakeClient({"resumo": "Ok", "achados": [], "observacoes_gerais": []})
    c_v1 = CachedClient(fake, cache_dir=tmp_path, modelo="m1", versao_prompt="v1")
    c_v2 = CachedClient(fake, cache_dir=tmp_path, modelo="m1", versao_prompt="v2")
    c_m2 = CachedClient(fake, cache_dir=tmp_path, modelo="m2", versao_prompt="v1")
    c_low = CachedClient(
        fake,
        cache_dir=tmp_path,
        modelo="m1",
        versao_prompt="v1",
        extra_chave={"nivel_raciocinio": "LOW"},
    )

    c_v1.gerar_json(texto_politica_exemplo, dict)
    c_v2.gerar_json(texto_politica_exemplo, dict)
    c_m2.gerar_json(texto_politica_exemplo, dict)
    c_low.gerar_json(texto_politica_exemplo, dict)

    assert len(fake.chamadas) == 4


def test_pipeline_url_com_web_fetcher_e_keyword_baseline() -> None:
    html = (FIXTURES_DIR / "pagina_simples.html").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=html)

    servico = criar_servico(abordagem="keyword", usar_cache=False, usar_log=False)
    servico.fetcher = WebFetcher(transport=httpx.MockTransport(handler))

    relatorio = servico.analisar_url("https://exemplo.com/privacidade")
    assert relatorio.metadados.origem == "url"
    assert relatorio.metadados.abordagem == "keyword"
    assert all(a.ancorado for a in relatorio.achados)
    encontradas = {
        s.categoria_id
        for s in relatorio.situacao_categorias
        if s.situacao == SituacaoCategoria.ENCONTRADA
    }
    assert "compartilhamento_dados_terceiros" in encontradas
    assert "alteracao_unilateral_condicoes" in encontradas


def test_regra_de_dependencia_das_camadas() -> None:
    """Garante que domain nao importa camadas externas e apenas ui importa streamlit."""
    pkg = DIRETORIO_RAIZ / "privacylens"
    for py_file in pkg.rglob("*.py"):
        arvore = ast.parse(py_file.read_text(encoding="utf-8"))
        imports: list[str] = []
        for node in ast.walk(arvore):
            if isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.append(node.module)

        rel = py_file.relative_to(pkg).as_posix()
        if not rel.startswith("ui/"):
            assert all(not imp.startswith("streamlit") for imp in imports), (
                f"Import proibido de streamlit fora de ui/: {rel}"
            )
        if rel.startswith("domain/"):
            proibidos = ("privacylens.application", "privacylens.ports", "privacylens.adapters", "privacylens.ui", "httpx", "yaml", "google")
            assert all(not imp.startswith(proibidos) for imp in imports), (
                f"Camada domain importou dependencia externa em {rel}: {imports}"
            )
