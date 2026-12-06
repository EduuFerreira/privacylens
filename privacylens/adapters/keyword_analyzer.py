"""Baseline alternativo por palavras-chave implementando a porta LLMClient (Strategy)."""

from __future__ import annotations

import re
import time
import unicodedata
from typing import Any

from privacylens.application.prompt_builder import MARCADOR_FIM, MARCADOR_INICIO
from privacylens.domain.models import Categoria


def _normalizar_busca(texto: str) -> str:
    sem_acentos = "".join(
        ch for ch in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(ch)
    )
    return re.sub(r"\s+", " ", sem_acentos).lower().strip()


class KeywordAnalyzer:
    """Analisador heuristico simples por palavras-chave usando a mesma interface LLMClient."""

    def __init__(
        self,
        categorias: list[Categoria],
        modelo: str = "baseline-palavras-chave",
    ) -> None:
        self.categorias = categorias
        self.modelo = modelo
        self.ultima_execucao: dict[str, Any] = {}

    def gerar_json(self, prompt: str, schema: type) -> dict:
        """Analisa o documento extraido do prompt e retorna JSON no esquema do AnalisadorService."""
        inicio = time.perf_counter()
        texto_documento = self._extrair_documento_do_prompt(prompt)
        sentencas = self._dividir_sentencas_literais(texto_documento)

        achados: list[dict[str, Any]] = []
        vistos: set[tuple[str, str]] = set()

        for sentenca in sentencas:
            sentenca_norm = _normalizar_busca(sentenca)
            if len(sentenca_norm) < 10:
                continue

            for categoria in self.categorias:
                palavras_encontradas = [
                    kw
                    for kw in categoria.palavras_chave
                    if _normalizar_busca(kw) and _normalizar_busca(kw) in sentenca_norm
                ]
                if not palavras_encontradas:
                    continue

                chave = (categoria.id, sentenca)
                if chave in vistos:
                    continue
                vistos.add(chave)

                termos_txt = ", ".join(palavras_encontradas[:3])
                achados.append(
                    {
                        "categoria_id": categoria.id,
                        "trecho_original": sentenca,
                        "explicacao": (
                            f"O trecho menciona termos associados a '{categoria.nome}' ({termos_txt}). "
                            "Confira o contexto da cláusula para verificar se há risco efetivo."
                        ),
                        "observacao_limitacao": (
                            "Identificação automática por palavras-chave (baseline); "
                            "não avalia negações ou contexto semântico."
                        ),
                    }
                )

        if achados:
            resumo = (
                f"Análise heurística por palavras-chave identificou {len(achados)} "
                "trecho(s) potencialmente relacionado(s) às categorias monitoradas."
            )
        else:
            resumo = (
                "Análise heurística por palavras-chave não encontrou termos correspondentes "
                "às categorias configuradas."
            )

        latencia_ms = (time.perf_counter() - inicio) * 1000.0
        self.ultima_execucao = {
            "modelo": self.modelo,
            "tokens_entrada": 0,
            "tokens_saida": 0,
            "tokens_raciocinio": 0,
            "tokens_total": 0,
            "latencia_ms": round(latencia_ms, 2),
            "latencia_chamada_ms": round(latencia_ms, 2),
            "tentativas_llm": 1,
            "tempo_espera_segundos": 0.0,
            "nivel_raciocinio": None,
            "em_cache": False,
        }

        return {
            "resumo": resumo,
            "achados": achados,
            "praticas_fora_escopo": [],
            "observacoes_gerais": [
                "Resultado gerado pelo baseline por palavras-chave para comparação metodológica."
            ],
        }

    @staticmethod
    def _extrair_documento_do_prompt(prompt: str) -> str:
        if MARCADOR_INICIO in prompt and MARCADOR_FIM in prompt:
            parte = prompt.split(MARCADOR_INICIO, 1)[1]
            return parte.split(MARCADOR_FIM, 1)[0].strip()
        return prompt

    @staticmethod
    def _dividir_sentencas_literais(texto: str) -> list[str]:
        return [
            m.group(0).strip()
            for m in re.finditer(r"[^.!?\n]+(?:[.!?]+|\n|$)", texto)
            if m.group(0).strip()
        ]
