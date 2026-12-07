"""Decorador de registro de execucao (modelo, latencia, tokens) para LLMClient."""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from privacylens.ports.llm import LLMClient


class LoggingClient:
    """Envolve outro LLMClient registrando latencia, modelo, tokens e falhas."""

    def __init__(
        self,
        inner: LLMClient,
        log_path: str | Path | None = "logs/execucoes.jsonl",
        versao_prompt: str = "v1",
        logger: logging.Logger | None = None,
    ) -> None:
        self._inner = inner
        self.log_path = Path(log_path) if log_path is not None else None
        self.versao_prompt = versao_prompt
        self._logger = logger or logging.getLogger("privacylens.llm")
        self.modelo = str(getattr(inner, "modelo", "desconhecido"))
        self.ultima_execucao: dict[str, Any] = {}
        self.registros: list[dict[str, Any]] = []

    def gerar_json(self, prompt: str, schema: type) -> dict:
        """Executa a chamada interna e registra metricas de desempenho em memoria e disco."""
        inicio = time.perf_counter()
        try:
            resultado = self._inner.gerar_json(prompt, schema)
            latencia_ms = (time.perf_counter() - inicio) * 1000.0
            execucao_interna = dict(getattr(self._inner, "ultima_execucao", {}) or {})

            modelo = str(execucao_interna.get("modelo") or self.modelo)
            tokens_entrada = int(execucao_interna.get("tokens_entrada") or 0)
            tokens_saida = int(execucao_interna.get("tokens_saida") or 0)
            tokens_raciocinio = int(execucao_interna.get("tokens_raciocinio") or 0)
            tokens_total = int(
                execucao_interna.get("tokens_total")
                or (tokens_entrada + tokens_saida + tokens_raciocinio)
            )
            em_cache = bool(execucao_interna.get("em_cache", False))
            latencia_final = float(execucao_interna.get("latencia_ms") or latencia_ms)
            latencia_chamada = float(
                execucao_interna.get("latencia_chamada_ms") or latencia_final
            )
            tentativas_llm = int(
                execucao_interna["tentativas_llm"]
                if "tentativas_llm" in execucao_interna
                else (0 if em_cache else 1)
            )
            tempo_espera = float(execucao_interna.get("tempo_espera_segundos") or 0.0)
            nivel_raciocinio = execucao_interna.get("nivel_raciocinio")

            registro = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "modelo": modelo,
                "versao_prompt": self.versao_prompt,
                "latencia_ms": round(latencia_final, 2),
                "latencia_chamada_ms": round(latencia_chamada, 2),
                "tokens_entrada": tokens_entrada,
                "tokens_saida": tokens_saida,
                "tokens_raciocinio": tokens_raciocinio,
                "tokens_total": tokens_total,
                "tentativas_llm": tentativas_llm,
                "tempo_espera_segundos": round(tempo_espera, 3),
                "nivel_raciocinio": nivel_raciocinio,
                "em_cache": em_cache,
                "sucesso": True,
                "erro": None,
            }
            self.ultima_execucao = {
                "modelo": modelo,
                "tokens_entrada": tokens_entrada,
                "tokens_saida": tokens_saida,
                "tokens_raciocinio": tokens_raciocinio,
                "tokens_total": tokens_total,
                "latencia_ms": round(latencia_final, 2),
                "latencia_chamada_ms": round(latencia_chamada, 2),
                "tentativas_llm": tentativas_llm,
                "tempo_espera_segundos": round(tempo_espera, 3),
                "nivel_raciocinio": nivel_raciocinio,
                "em_cache": em_cache,
            }
            self._persistir_registro(registro)
            return resultado
        except Exception as exc:
            latencia_ms = (time.perf_counter() - inicio) * 1000.0
            execucao_interna = dict(getattr(self._inner, "ultima_execucao", {}) or {})
            registro = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "modelo": self.modelo,
                "versao_prompt": self.versao_prompt,
                "latencia_ms": round(latencia_ms, 2),
                "latencia_chamada_ms": 0.0,
                "tokens_entrada": 0,
                "tokens_saida": 0,
                "tokens_raciocinio": 0,
                "tokens_total": 0,
                "tentativas_llm": int(execucao_interna.get("tentativas_llm") or 1),
                "tempo_espera_segundos": float(
                    execucao_interna.get("tempo_espera_segundos") or 0.0
                ),
                "nivel_raciocinio": execucao_interna.get("nivel_raciocinio"),
                "em_cache": False,
                "sucesso": False,
                "erro": f"{type(exc).__name__}: {exc}",
            }
            self._persistir_registro(registro)
            raise

    def _persistir_registro(self, registro: dict[str, Any]) -> None:
        self.registros.append(registro)
        self._logger.info(
            "LLM execucao modelo=%s prompt=%s latencia_ms=%.2f tokens=%d cache=%s sucesso=%s",
            registro["modelo"],
            registro["versao_prompt"],
            registro["latencia_ms"],
            registro["tokens_total"],
            registro["em_cache"],
            registro["sucesso"],
        )
        if self.log_path is not None:
            try:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("a", encoding="utf-8") as arq:
                    arq.write(json.dumps(registro, ensure_ascii=False) + "\n")
            except OSError as exc:
                self._logger.warning("Nao foi possivel gravar log em %s: %s", self.log_path, exc)
