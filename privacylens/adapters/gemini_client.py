"""Adaptador real para a API do Google Gemini usando o SDK google-genai."""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from privacylens.domain.models import (
    ConfiguracaoLLMError,
    LimiteUsoGeminiError,
    RespostaMalformadaError,
)


# 429/503 so contam como palavra inteira ("column 1429" nao deve casar com 429).
_PADRAO_ERRO_TRANSITORIO = re.compile(
    r"\b(?:429|503)\b|RESOURCE_EXHAUSTED|RATE[ _]LIMIT|TOO MANY REQUESTS|UNAVAILABLE",
    re.IGNORECASE,
)


class GeminiClient:
    """Cliente LLM para Google Gemini com saida estruturada em JSON e retry de cota."""

    def __init__(
        self,
        modelo: str = "gemini-2.5-flash",
        temperatura: float = 0.1,
        api_key: str | None = None,
        max_tentativas_rate_limit: int = 4,
        espera_inicial_segundos: float = 2.0,
        fator_backoff: float = 2.0,
        nivel_raciocinio: str | None = None,
        thinking_budget: int | None = None,
        sdk_client: Any | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.modelo = os.getenv("GEMINI_MODEL") or modelo
        self.temperatura = temperatura
        self._api_key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY")
        self.max_tentativas_rate_limit = max(1, max_tentativas_rate_limit)
        self.espera_inicial_segundos = espera_inicial_segundos
        self.fator_backoff = fator_backoff
        self.nivel_raciocinio = nivel_raciocinio
        self.thinking_budget = thinking_budget
        self._sdk_client = sdk_client
        self._sleep = sleep_fn
        self.ultima_execucao: dict[str, Any] = {}

    def gerar_json(self, prompt: str, schema: type) -> dict:
        """Envia o prompt ao Gemini exigindo JSON aderente ao modelo Pydantic informado."""
        client = self._obter_sdk_client()
        config = self._construir_config(schema)

        ultima_exc: Exception | None = None
        inicio_total = time.perf_counter()
        tempo_espera_segundos = 0.0

        for tentativa in range(1, self.max_tentativas_rate_limit + 1):
            inicio_chamada = time.perf_counter()
            try:
                response = client.models.generate_content(
                    model=self.modelo,
                    contents=prompt,
                    config=config,
                )
                latencia_chamada_ms = (time.perf_counter() - inicio_chamada) * 1000.0
                latencia_total_ms = (time.perf_counter() - inicio_total) * 1000.0
                resultado = self._extrair_dicionario(response)
                self._registrar_uso(
                    response=response,
                    latencia_total_ms=latencia_total_ms,
                    latencia_chamada_ms=latencia_chamada_ms,
                    tentativas_llm=tentativa,
                    tempo_espera_segundos=tempo_espera_segundos,
                )
                return resultado
            except Exception as exc:
                if self._eh_erro_limite_ou_transitorio(exc):
                    ultima_exc = exc
                    if tentativa < self.max_tentativas_rate_limit:
                        espera = self.espera_inicial_segundos * (self.fator_backoff ** (tentativa - 1))
                        tempo_espera_segundos += espera
                        self._sleep(espera)
                        continue
                    latencia_total_ms = (time.perf_counter() - inicio_total) * 1000.0
                    self.ultima_execucao = {
                        "modelo": self.modelo,
                        "tokens_entrada": 0,
                        "tokens_saida": 0,
                        "tokens_raciocinio": 0,
                        "tokens_total": 0,
                        "latencia_ms": round(latencia_total_ms, 2),
                        "latencia_chamada_ms": 0.0,
                        "tentativas_llm": tentativa,
                        "tempo_espera_segundos": round(tempo_espera_segundos, 3),
                        "nivel_raciocinio": self._rotulo_raciocinio(),
                        "em_cache": False,
                    }
                    raise LimiteUsoGeminiError(
                        "Limite de uso da API gratuita do Gemini atingido ou serviço temporariamente "
                        "indisponível após novas tentativas. Aguarde alguns instantes e tente novamente."
                    ) from exc
                latencia_total_ms = (time.perf_counter() - inicio_total) * 1000.0
                self.ultima_execucao = {
                    "modelo": self.modelo,
                    "tokens_entrada": 0,
                    "tokens_saida": 0,
                    "tokens_raciocinio": 0,
                    "tokens_total": 0,
                    "latencia_ms": round(latencia_total_ms, 2),
                    "latencia_chamada_ms": 0.0,
                    "tentativas_llm": tentativa,
                    "tempo_espera_segundos": round(tempo_espera_segundos, 3),
                    "nivel_raciocinio": self._rotulo_raciocinio(),
                    "em_cache": False,
                }
                raise

        raise LimiteUsoGeminiError(
            f"Falha ao consultar a API do Gemini após novas tentativas: {ultima_exc}"
        )

    def _obter_sdk_client(self) -> Any:
        if self._sdk_client is not None:
            return self._sdk_client

        if not self._api_key or not self._api_key.strip():
            raise ConfiguracaoLLMError(
                "Chave GEMINI_API_KEY não configurada. Defina a variável no arquivo .env "
                "ou no ambiente antes de executar análises com o Gemini."
            )

        try:
            from google import genai
        except ImportError as exc:
            raise ConfiguracaoLLMError(
                "Pacote 'google-genai' não instalado. Execute: pip install -r requirements.txt"
            ) from exc

        self._sdk_client = genai.Client(api_key=self._api_key.strip())
        return self._sdk_client

    def _rotulo_raciocinio(self) -> str | None:
        if self.nivel_raciocinio:
            return self.nivel_raciocinio.strip().upper()
        if self.thinking_budget is not None:
            return f"budget={self.thinking_budget}"
        return None

    def _construir_config(self, schema: type) -> Any:
        try:
            from google.genai import types

            kwargs: dict[str, Any] = {
                "temperature": self.temperatura,
                "response_mime_type": "application/json",
                "response_schema": schema,
            }
            if self.nivel_raciocinio is not None or self.thinking_budget is not None:
                thinking_kwargs: dict[str, Any] = {}
                if self.nivel_raciocinio is not None:
                    nivel = self.nivel_raciocinio.strip().upper()
                    if hasattr(types, "ThinkingLevel") and hasattr(types.ThinkingLevel, nivel):
                        thinking_kwargs["thinking_level"] = getattr(types.ThinkingLevel, nivel)
                    else:
                        thinking_kwargs["thinking_level"] = nivel
                if self.thinking_budget is not None:
                    thinking_kwargs["thinking_budget"] = int(self.thinking_budget)
                kwargs["thinking_config"] = types.ThinkingConfig(**thinking_kwargs)
            return types.GenerateContentConfig(**kwargs)
        except ImportError:
            cfg = {
                "temperature": self.temperatura,
                "response_mime_type": "application/json",
                "response_schema": schema,
            }
            if self.nivel_raciocinio is not None or self.thinking_budget is not None:
                cfg["thinking_config"] = {
                    k: v
                    for k, v in {
                        "thinking_level": self.nivel_raciocinio,
                        "thinking_budget": self.thinking_budget,
                    }.items()
                    if v is not None
                }
            return cfg

    @staticmethod
    def _eh_erro_limite_ou_transitorio(exc: Exception) -> bool:
        # Erro gerado por nossa propria validacao da resposta (ex.: JSON truncado) nao e erro de
        # cota: sua mensagem pode conter numeros como "column 429" e nao deve acionar o backoff.
        if isinstance(exc, RespostaMalformadaError):
            return False

        codigo = getattr(exc, "code", None) or getattr(exc, "status_code", None)
        if codigo in (429, 503):
            return True

        return _PADRAO_ERRO_TRANSITORIO.search(str(exc)) is not None

    @staticmethod
    def _extrair_dicionario(response: Any) -> dict:
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, BaseModel):
            return parsed.model_dump()
        if isinstance(parsed, dict):
            return parsed

        texto = getattr(response, "text", None)
        if not texto or not isinstance(texto, str):
            raise RespostaMalformadaError("A API do Gemini retornou resposta vazia.")

        try:
            dados = json.loads(texto)
        except json.JSONDecodeError as exc:
            raise RespostaMalformadaError(
                f"A resposta do Gemini não é um JSON válido: {exc}"
            ) from exc

        if not isinstance(dados, dict):
            raise RespostaMalformadaError("A resposta JSON do Gemini não é um objeto.")
        return dados

    def _registrar_uso(
        self,
        response: Any,
        latencia_total_ms: float,
        latencia_chamada_ms: float,
        tentativas_llm: int,
        tempo_espera_segundos: float,
    ) -> None:
        uso = getattr(response, "usage_metadata", None)
        tokens_entrada = int(getattr(uso, "prompt_token_count", 0) or 0)
        tokens_saida = int(getattr(uso, "candidates_token_count", 0) or 0)
        tokens_raciocinio = int(getattr(uso, "thoughts_token_count", 0) or 0)
        tokens_total = int(
            getattr(uso, "total_token_count", 0)
            or (tokens_entrada + tokens_saida + tokens_raciocinio)
        )

        self.ultima_execucao = {
            "modelo": self.modelo,
            "tokens_entrada": tokens_entrada,
            "tokens_saida": tokens_saida,
            "tokens_raciocinio": tokens_raciocinio,
            "tokens_total": tokens_total,
            "latencia_ms": round(latencia_total_ms, 2),
            "latencia_chamada_ms": round(latencia_chamada_ms, 2),
            "tentativas_llm": tentativas_llm,
            "tempo_espera_segundos": round(tempo_espera_segundos, 3),
            "nivel_raciocinio": self._rotulo_raciocinio(),
            "em_cache": False,
        }
