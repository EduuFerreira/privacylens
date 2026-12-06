"""Contrato de comunicacao com provedores de modelo de linguagem."""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class LLMClient(Protocol):
    """Porta para servicos ou estrategias de analise que retornam JSON estruturado."""

    def gerar_json(self, prompt: str, schema: type) -> dict:
        """Gera um dicionario JSON aderente ao esquema fornecido."""
        ...
