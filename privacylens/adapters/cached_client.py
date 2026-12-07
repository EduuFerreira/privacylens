"""Decorador de cache em disco para clientes LLMClient."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from privacylens.ports.llm import LLMClient


class CachedClient:
    """Envolve outro LLMClient guardando respostas validas em disco por hash."""

    def __init__(
        self,
        inner: LLMClient,
        cache_dir: str | Path = ".cache/llm",
        modelo: str | None = None,
        versao_prompt: str = "v1",
        habilitado: bool = True,
        extra_chave: dict[str, Any] | None = None,
    ) -> None:
        self._inner = inner
        self.cache_dir = Path(cache_dir)
        self.modelo = modelo or str(getattr(inner, "modelo", "desconhecido"))
        self.versao_prompt = versao_prompt
        self.habilitado = habilitado
        self.extra_chave = extra_chave or {}
        self.ultima_execucao: dict[str, Any] = {}

    def gerar_json(self, prompt: str, schema: type) -> dict:
        """Retorna resposta do cache quando existente ou delega e persiste em disco."""
        if not self.habilitado:
            resultado = self._inner.gerar_json(prompt, schema)
            self.ultima_execucao = dict(getattr(self._inner, "ultima_execucao", {}) or {})
            return resultado

        inicio = time.perf_counter()
        caminho = self._caminho_cache(prompt, schema)

        conteudo = self._ler_cache(caminho)
        if conteudo is not None:
            latencia_ms = (time.perf_counter() - inicio) * 1000.0
            execucao_bruta = conteudo.get("execucao")
            execucao_salva = dict(execucao_bruta) if isinstance(execucao_bruta, dict) else {}
            execucao_salva.update(
                {
                    "modelo": execucao_salva.get("modelo", self.modelo),
                    "tokens_entrada": 0,
                    "tokens_saida": 0,
                    "tokens_raciocinio": 0,
                    "tokens_total": 0,
                    "latencia_ms": round(latencia_ms, 2),
                    "latencia_chamada_ms": round(latencia_ms, 2),
                    "tentativas_llm": 0,
                    "tempo_espera_segundos": 0.0,
                    "em_cache": True,
                }
            )
            self.ultima_execucao = execucao_salva
            return dict(conteudo["resultado"])

        resultado = self._inner.gerar_json(prompt, schema)
        execucao = dict(getattr(self._inner, "ultima_execucao", {}) or {})

        if self._resposta_valida_para_cache(resultado, schema):
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "modelo": self.modelo,
                "versao_prompt": self.versao_prompt,
                "resultado": resultado,
                "execucao": execucao,
            }
            caminho.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        self.ultima_execucao = execucao
        return resultado

    @staticmethod
    def _ler_cache(caminho: Path) -> dict[str, Any] | None:
        """Le uma entrada de cache; arquivo ausente, corrompido ou incompleto conta como falha de cache."""
        try:
            conteudo = json.loads(caminho.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(conteudo, dict) or not isinstance(conteudo.get("resultado"), dict):
            return None
        return conteudo

    def _caminho_cache(self, prompt: str, schema: type) -> Path:
        chave_bruta = json.dumps(
            {
                "prompt": prompt,
                "versao_prompt": self.versao_prompt,
                "modelo": self.modelo,
                "schema": getattr(schema, "__name__", str(schema)),
                **self.extra_chave,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        digest = hashlib.sha256(chave_bruta.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.json"

    @staticmethod
    def _resposta_valida_para_cache(resultado: Any, schema: type) -> bool:
        if not isinstance(resultado, dict):
            return False
        if hasattr(schema, "model_validate"):
            try:
                schema.model_validate(resultado)
            except Exception:
                return False
        return True
