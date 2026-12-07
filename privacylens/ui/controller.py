"""Controller Streamlit com callbacks, cache_resource e session_state."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

import streamlit as st

from privacylens.application.analyzer import AnalisadorService
from privacylens.domain.models import ErroCapturaURLError, PrivacyLensError
from privacylens.ui.views import (
    configurar_pagina,
    renderizar_cabecalho_e_avisos,
    renderizar_entrada,
    renderizar_relatorio,
)


@st.cache_resource
def _obter_servico_em_cache(
    _servico_factory: Callable[[dict[str, Any]], AnalisadorService],
    config_chave: str,
    _config: dict[str, Any],
) -> AnalisadorService:
    del config_chave
    return _servico_factory(_config)


def _inicializar_estado() -> None:
    if "relatorio_atual" not in st.session_state:
        st.session_state["relatorio_atual"] = None
    if "erro_atual" not in st.session_state:
        st.session_state["erro_atual"] = None
    if "sugerir_aba_texto" not in st.session_state:
        st.session_state["sugerir_aba_texto"] = False


def _sincronizar_secrets_streamlit() -> None:
    """Carrega st.secrets no ambiente (usado no Streamlit Community Cloud)."""
    if hasattr(st.secrets, "load_if_toml_exists") and st.secrets.load_if_toml_exists():
        for chave in ("GEMINI_API_KEY", "GEMINI_MODEL"):
            if chave in st.secrets and not os.getenv(chave):
                os.environ[chave] = str(st.secrets[chave])


def executar_app(
    servico_factory: Callable[[dict[str, Any]], AnalisadorService],
    config: dict[str, Any],
) -> None:
    """Inicia a interface Streamlit conectada ao servico de aplicacao."""
    configurar_pagina()
    _inicializar_estado()
    _sincronizar_secrets_streamlit()
    renderizar_cabecalho_e_avisos()

    chave_cache = (
        f"{config.get('llm', {}).get('modelo', '')}:"
        f"{config.get('llm', {}).get('nivel_raciocinio', '')}:"
        f"{config.get('llm', {}).get('thinking_budget', '')}:"
        f"{config.get('prompt', {}).get('versao_ativa', '')}:"
        f"{config.get('cache', {}).get('habilitado', True)}:"
        f"{bool(os.getenv('GEMINI_API_KEY'))}"
    )
    servico = _obter_servico_em_cache(servico_factory, chave_cache, config)
    max_caracteres = int(config.get("documento", {}).get("max_caracteres", 40_000))

    def _lidar_texto(texto: str) -> None:
        st.session_state["erro_atual"] = None
        st.session_state["sugerir_aba_texto"] = False
        try:
            with st.spinner("Analisando documento..."):
                relatorio = servico.analisar_texto(texto, origem="texto")
            st.session_state["relatorio_atual"] = relatorio
        except PrivacyLensError as exc:
            st.session_state["relatorio_atual"] = None
            st.session_state["erro_atual"] = str(exc)
        except Exception as exc:
            st.session_state["relatorio_atual"] = None
            st.session_state["erro_atual"] = f"Erro inesperado ao analisar o documento: {exc}"

    def _lidar_url(url: str) -> None:
        st.session_state["erro_atual"] = None
        st.session_state["sugerir_aba_texto"] = False
        try:
            with st.spinner("Buscando página e analisando documento..."):
                relatorio = servico.analisar_url(url)
            st.session_state["relatorio_atual"] = relatorio
        except ErroCapturaURLError as exc:
            st.session_state["relatorio_atual"] = None
            st.session_state["erro_atual"] = str(exc)
            st.session_state["sugerir_aba_texto"] = exc.sugerir_colar_texto
        except PrivacyLensError as exc:
            st.session_state["relatorio_atual"] = None
            st.session_state["erro_atual"] = str(exc)
        except Exception as exc:
            st.session_state["relatorio_atual"] = None
            st.session_state["erro_atual"] = f"Erro inesperado ao analisar a URL: {exc}"

    renderizar_entrada(
        max_caracteres=max_caracteres,
        on_analisar_texto=_lidar_texto,
        on_analisar_url=_lidar_url,
        sugerir_aba_texto=bool(st.session_state["sugerir_aba_texto"]),
        erro_atual=st.session_state["erro_atual"],
    )

    relatorio = st.session_state.get("relatorio_atual")
    if relatorio is not None:
        renderizar_relatorio(relatorio)
