"""Testes de integracao offline do WebFetcher usando HTML salvo e MockTransport."""

from __future__ import annotations

import httpx
import pytest

from privacylens.adapters.web_fetcher import WebFetcher
from privacylens.domain.models import (
    ErroCapturaURLError,
    ExtracaoInsuficienteError,
    URLInvalidaError,
)
from tests.conftest import FIXTURES_DIR


def test_web_fetcher_extrai_conteudo_de_pagina_simples() -> None:
    html = (FIXTURES_DIR / "pagina_simples.html").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://exemplo.com/privacidade"
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text=html,
        )

    fetcher = WebFetcher(transport=httpx.MockTransport(handler))
    texto = fetcher.buscar("https://exemplo.com/privacidade")

    assert "Politica de Privacidade do Servico Exemplo" in texto
    assert "parceiros comerciais" in texto
    assert "Copyright Exemplo 2026" not in texto


def test_web_fetcher_detecta_pagina_vazia_ou_carregada_por_js() -> None:
    html = (FIXTURES_DIR / "pagina_vazia_js.html").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text=html,
        )

    fetcher = WebFetcher(transport=httpx.MockTransport(handler))
    with pytest.raises(ExtracaoInsuficienteError) as exc_info:
        fetcher.buscar("https://exemplo.com/spa")
    assert "colar texto" in str(exc_info.value).lower()


def test_web_fetcher_detecta_pagina_bloqueada_403() -> None:
    html = (FIXTURES_DIR / "pagina_bloqueada.html").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            403,
            headers={"content-type": "text/html; charset=utf-8"},
            text=html,
        )

    fetcher = WebFetcher(transport=httpx.MockTransport(handler))
    with pytest.raises(ExtracaoInsuficienteError) as exc_info:
        fetcher.buscar("https://exemplo.com/bloqueado")
    assert "colar texto" in str(exc_info.value).lower()


def test_web_fetcher_valida_esquema_http_https_e_limite_de_tamanho() -> None:
    fetcher = WebFetcher(max_bytes=50)

    with pytest.raises(URLInvalidaError):
        fetcher.buscar("file:///etc/passwd")
    with pytest.raises(URLInvalidaError):
        fetcher.buscar("ftp://exemplo.com/termos.txt")
    with pytest.raises(URLInvalidaError):
        fetcher.buscar("endereco-sem-esquema")

    def handler_grande(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text="<html><body>" + ("conteudo longo " * 20) + "</body></html>",
        )

    fetcher_limite = WebFetcher(max_bytes=50, transport=httpx.MockTransport(handler_grande))
    with pytest.raises(ErroCapturaURLError):
        fetcher_limite.buscar("https://exemplo.com/grande")


def test_web_fetcher_trata_timeout() -> None:
    def handler_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout simulado", request=request)

    fetcher = WebFetcher(timeout_segundos=1.0, transport=httpx.MockTransport(handler_timeout))
    with pytest.raises(ErroCapturaURLError) as exc_info:
        fetcher.buscar("https://exemplo.com/lento")
    assert "colar texto" in str(exc_info.value).lower()
