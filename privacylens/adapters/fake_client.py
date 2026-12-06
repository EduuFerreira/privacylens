"""Dubles de teste offline (FakeClient e FakeFetcher)."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

from pydantic import BaseModel

from privacylens.domain.models import ErroCapturaURLError


class FakeClient:
    """Implementacao deterministica de LLMClient para testes sem internet."""

    def __init__(
        self,
        respostas: dict[str, Any] | str | BaseModel | Sequence[Any] | Callable[[str, type], Any],
        modelo: str = "fake-llm",
        tokens_entrada: int = 120,
        tokens_saida: int = 80,
        latencia_ms: float = 5.0,
    ) -> None:
        self._respostas = respostas
        self._indice = 0
        self.modelo = modelo
        self._tokens_entrada = tokens_entrada
        self._tokens_saida = tokens_saida
        self._latencia_ms = latencia_ms
        self.chamadas: list[str] = []
        self.ultima_execucao: dict[str, Any] = {}

    def gerar_json(self, prompt: str, schema: type) -> dict:
        """Retorna resposta configurada, suportando sequencias, excecoes e strings JSON."""
        self.chamadas.append(prompt)
        item = self._proximo_item(prompt, schema)

        if isinstance(item, BaseException):
            raise item

        if isinstance(item, BaseModel):
            resultado = item.model_dump()
        elif isinstance(item, str):
            resultado = json.loads(item)
        elif isinstance(item, dict):
            resultado = dict(item)
        else:
            raise TypeError(f"Tipo de resposta nao suportado no FakeClient: {type(item)!r}")

        self.ultima_execucao = {
            "modelo": self.modelo,
            "tokens_entrada": self._tokens_entrada,
            "tokens_saida": self._tokens_saida,
            "tokens_raciocinio": 0,
            "tokens_total": self._tokens_entrada + self._tokens_saida,
            "latencia_ms": self._latencia_ms,
            "latencia_chamada_ms": self._latencia_ms,
            "tentativas_llm": 1,
            "tempo_espera_segundos": 0.0,
            "nivel_raciocinio": None,
            "em_cache": False,
        }
        return resultado

    def _proximo_item(self, prompt: str, schema: type) -> Any:
        if callable(self._respostas):
            return self._respostas(prompt, schema)

        if isinstance(self._respostas, (list, tuple)):
            if not self._respostas:
                raise ValueError("FakeClient recebeu uma lista vazia de respostas.")
            pos = min(self._indice, len(self._respostas) - 1)
            self._indice += 1
            return self._respostas[pos]

        return self._respostas


class FakeFetcher:
    """Implementacao deterministica de DocumentFetcher para testes sem internet."""

    def __init__(
        self,
        conteudo: str | Exception | dict[str, str | Exception],
    ) -> None:
        self._conteudo = conteudo
        self.urls_chamadas: list[str] = []

    def buscar(self, url: str) -> str:
        """Retorna o texto configurado ou dispara a excecao simulada."""
        self.urls_chamadas.append(url)
        if isinstance(self._conteudo, dict):
            if url not in self._conteudo:
                raise ErroCapturaURLError(f"URL nao configurada no FakeFetcher: {url}")
            valor = self._conteudo[url]
        else:
            valor = self._conteudo

        if isinstance(valor, BaseException):
            raise valor
        return valor
