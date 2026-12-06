"""Contrato para obtencao de texto de documentos externos (ex.: URL)."""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class DocumentFetcher(Protocol):
    """Porta para buscar e extrair o texto principal de uma URL."""

    def buscar(self, url: str) -> str:
        """Recupera o texto principal do documento a partir da URL informada."""
        ...
