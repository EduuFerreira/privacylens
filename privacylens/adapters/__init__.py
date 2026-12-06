"""Camada de adaptadores: implementacoes concretas das portas da aplicacao."""

from privacylens.adapters.cached_client import CachedClient
from privacylens.adapters.fake_client import FakeClient, FakeFetcher
from privacylens.adapters.gemini_client import GeminiClient
from privacylens.adapters.keyword_analyzer import KeywordAnalyzer
from privacylens.adapters.logging_client import LoggingClient
from privacylens.adapters.web_fetcher import WebFetcher

__all__ = [
    "CachedClient",
    "FakeClient",
    "FakeFetcher",
    "GeminiClient",
    "KeywordAnalyzer",
    "LoggingClient",
    "WebFetcher",
]
