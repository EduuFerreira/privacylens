"""Portas (contratos) da aplicacao usando typing.Protocol."""

from privacylens.ports.fetcher import DocumentFetcher
from privacylens.ports.llm import LLMClient

__all__ = ["DocumentFetcher", "LLMClient"]
