"""Raiz de composicao do PrivacyLens AI: carrega configuracao, monta adaptadores e inicia a UI."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from privacylens.adapters.cached_client import CachedClient
from privacylens.adapters.gemini_client import GeminiClient
from privacylens.adapters.keyword_analyzer import KeywordAnalyzer
from privacylens.adapters.logging_client import LoggingClient
from privacylens.adapters.web_fetcher import WebFetcher
from privacylens.application.analyzer import AnalisadorService
from privacylens.application.prompt_builder import PromptBuilder
from privacylens.domain.models import Categoria
from privacylens.ports.llm import LLMClient

DIRETORIO_RAIZ = Path(__file__).resolve().parent


def carregar_yaml(caminho: str | Path) -> dict[str, Any]:
    """Carrega um arquivo YAML relativo a raiz do projeto."""
    alvo = Path(caminho)
    if not alvo.is_absolute():
        alvo = DIRETORIO_RAIZ / alvo
    with alvo.open("r", encoding="utf-8") as arq:
        dados = yaml.safe_load(arq) or {}
    return dict(dados)


def carregar_configuracao(caminho: str | Path = "config/config.yaml") -> dict[str, Any]:
    """Carrega configuracao principal e variaveis de ambiente."""
    load_dotenv(DIRETORIO_RAIZ / ".env")
    return carregar_yaml(caminho)


def carregar_categorias(caminho: str | Path = "config/categorias.yaml") -> list[Categoria]:
    """Carrega lista de categorias monitoradas a partir de config/categorias.yaml."""
    dados = carregar_yaml(caminho)
    itens = dados.get("categorias", [])
    return [Categoria(**item) for item in itens]


def carregar_pesos_score(caminho: str | Path = "config/score_pesos.yaml") -> dict[str, Any]:
    """Carrega pesos do Score de Transparencia a partir de config/score_pesos.yaml."""
    return carregar_yaml(caminho)


def criar_prompt_builder(
    config: dict[str, Any],
    categorias: list[Categoria],
    versao_prompt: str | None = None,
) -> PromptBuilder:
    """Constroi PromptBuilder para a versao de prompt configurada."""
    cfg_prompt = config.get("prompt", {})
    versao = versao_prompt or str(cfg_prompt.get("versao_ativa", "v3"))
    arquivos = cfg_prompt.get("arquivos", {})
    caminho_rel = arquivos.get(versao, f"config/prompt_{versao}.txt")
    caminho = Path(caminho_rel)
    if not caminho.is_absolute():
        caminho = DIRETORIO_RAIZ / caminho
    template = caminho.read_text(encoding="utf-8")
    return PromptBuilder(categorias=categorias, template=template, versao=versao)


def criar_cliente_llm(
    config: dict[str, Any],
    categorias: list[Categoria],
    abordagem: str = "llm",
    versao_prompt: str | None = None,
    usar_cache: bool | None = None,
    usar_log: bool = True,
    llm_interno: LLMClient | None = None,
    nivel_raciocinio: str | None = None,
    thinking_budget: int | None = None,
) -> LLMClient:
    """Simple Factory: monta cliente LLM ou baseline com decoradores de cache e log."""
    cfg_llm = config.get("llm", {})
    cfg_cache = config.get("cache", {})
    cfg_log = config.get("logging", {})
    versao = versao_prompt or str(config.get("prompt", {}).get("versao_ativa", "v3"))
    nivel_eff = nivel_raciocinio if nivel_raciocinio is not None else cfg_llm.get("nivel_raciocinio")
    budget_eff = thinking_budget if thinking_budget is not None else cfg_llm.get("thinking_budget")

    if llm_interno is not None:
        cliente: LLMClient = llm_interno
    elif abordagem == "keyword":
        cliente = KeywordAnalyzer(categorias=categorias)
    elif abordagem == "llm":
        cliente = GeminiClient(
            modelo=str(cfg_llm.get("modelo", "gemini-2.5-flash")),
            temperatura=float(cfg_llm.get("temperatura", 0.1)),
            max_tentativas_rate_limit=int(cfg_llm.get("max_tentativas_rate_limit", 4)),
            espera_inicial_segundos=float(cfg_llm.get("espera_inicial_segundos", 2.0)),
            fator_backoff=float(cfg_llm.get("fator_backoff", 2.0)),
            nivel_raciocinio=str(nivel_eff) if nivel_eff is not None else None,
            thinking_budget=int(budget_eff) if budget_eff is not None else None,
        )
    else:
        raise ValueError(f"Abordagem nao suportada: '{abordagem}'. Use 'llm' ou 'keyword'.")

    cache_ativo = (
        bool(cfg_cache.get("habilitado", True))
        if usar_cache is None
        else bool(usar_cache)
    )
    if cache_ativo and abordagem == "llm":
        cache_dir = Path(str(cfg_cache.get("diretorio", ".cache/llm")))
        if not cache_dir.is_absolute():
            cache_dir = DIRETORIO_RAIZ / cache_dir
        extra_chave = {
            k: v
            for k, v in {
                "nivel_raciocinio": nivel_eff,
                "thinking_budget": budget_eff,
                "temperatura": cfg_llm.get("temperatura"),
            }.items()
            if v is not None
        }
        cliente = CachedClient(
            inner=cliente,
            cache_dir=cache_dir,
            modelo=str(getattr(cliente, "modelo", cfg_llm.get("modelo", "gemini-2.5-flash"))),
            versao_prompt=versao,
            habilitado=True,
            extra_chave=extra_chave or None,
        )

    if usar_log:
        log_dir = Path(str(cfg_log.get("diretorio", "logs")))
        if not log_dir.is_absolute():
            log_dir = DIRETORIO_RAIZ / log_dir
        log_file = log_dir / str(cfg_log.get("arquivo", "execucoes.jsonl"))
        cliente = LoggingClient(inner=cliente, log_path=log_file, versao_prompt=versao)

    return cliente


def criar_servico(
    config: dict[str, Any] | None = None,
    abordagem: str = "llm",
    versao_prompt: str | None = None,
    usar_cache: bool | None = None,
    usar_log: bool = True,
    llm_override: LLMClient | None = None,
    nivel_raciocinio: str | None = None,
    thinking_budget: int | None = None,
) -> AnalisadorService:
    """Monta e retorna uma instancia pronta de AnalisadorService."""
    cfg = config if config is not None else carregar_configuracao()
    categorias = carregar_categorias()
    pesos = carregar_pesos_score()
    versao = versao_prompt or str(cfg.get("prompt", {}).get("versao_ativa", "v3"))
    prompt_builder = criar_prompt_builder(cfg, categorias, versao_prompt=versao)

    cliente = criar_cliente_llm(
        config=cfg,
        categorias=categorias,
        abordagem=abordagem,
        versao_prompt=versao,
        usar_cache=usar_cache,
        usar_log=usar_log,
        llm_interno=llm_override,
        nivel_raciocinio=nivel_raciocinio,
        thinking_budget=thinking_budget,
    )

    cfg_web = cfg.get("web_fetcher", {})
    fetcher = WebFetcher(
        timeout_segundos=float(cfg_web.get("timeout_segundos", 15.0)),
        max_bytes=int(cfg_web.get("max_bytes_download", 2_097_152)),
        min_caracteres=int(cfg_web.get("min_caracteres_extracao", 200)),
        user_agent=str(cfg_web.get("user_agent", "PrivacyLensAI/0.1")),
    )

    cfg_doc = cfg.get("documento", {})
    cfg_llm = cfg.get("llm", {})

    return AnalisadorService(
        llm=cliente,
        fetcher=fetcher,
        prompt_builder=prompt_builder,
        categorias=categorias,
        config_pesos=pesos,
        min_caracteres=int(cfg_doc.get("min_caracteres", 50)),
        max_caracteres=int(cfg_doc.get("max_caracteres", 40_000)),
        max_tentativas_schema=int(cfg_llm.get("max_tentativas_schema", 2)),
        abordagem=abordagem,
    )


def main() -> None:
    """Inicia a aplicacao web Streamlit."""
    from privacylens.ui.controller import executar_app

    config = carregar_configuracao()
    executar_app(servico_factory=criar_servico, config=config)


if __name__ == "__main__":
    main()
