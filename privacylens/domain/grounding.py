"""Regras puras de verificacao de ancoragem literal dos trechos citados."""

from __future__ import annotations

import re
import unicodedata

from typing import TypeVar

from privacylens.domain.models import Achado, PraticaForaEscopo

_AVISO_NAO_ANCORADO = (
    "Atenção: este trecho não foi localizado literalmente no documento original; "
    "confira diretamente no texto-fonte."
)

_ItemAncoravel = TypeVar("_ItemAncoravel", Achado, PraticaForaEscopo)

_TABELA_ASPAS = str.maketrans(
    {
        "\u201c": '"',
        "\u201d": '"',
        "\u2018": "'",
        "\u2019": "'",
    }
)


def normalizar_espacos(texto: str) -> str:
    """Normaliza Unicode, quebras de linha e sequencias de espacos em um unico espaco."""
    if not texto:
        return ""
    normalizado = unicodedata.normalize("NFKC", texto)
    return re.sub(r"\s+", " ", normalizado).strip()


def verificar_ancoragem(trecho: str, texto_documento: str, tamanho_minimo: int = 5) -> bool:
    """Retorna True se o trecho citado existir no texto original apos normalizacao."""
    trecho_norm = normalizar_espacos(trecho)
    doc_norm = normalizar_espacos(texto_documento)

    if not trecho_norm or not doc_norm or len(trecho_norm) < tamanho_minimo:
        return False

    if trecho_norm in doc_norm:
        return True

    trecho_aspas = trecho_norm.translate(_TABELA_ASPAS)
    doc_aspas = doc_norm.translate(_TABELA_ASPAS)
    return trecho_aspas in doc_aspas


def _verificar_item(item: _ItemAncoravel, texto_documento: str) -> _ItemAncoravel:
    ancorado = verificar_ancoragem(item.trecho_original, texto_documento)
    observacao = item.observacao_limitacao
    if not ancorado:
        if observacao:
            if _AVISO_NAO_ANCORADO not in observacao:
                observacao = f"{observacao} | {_AVISO_NAO_ANCORADO}"
        else:
            observacao = _AVISO_NAO_ANCORADO

    return item.model_copy(
        update={
            "ancorado": ancorado,
            "observacao_limitacao": observacao,
        }
    )


def aplicar_ancoragem(achados: list[Achado], texto_documento: str) -> list[Achado]:
    """Avalia a ancoragem de cada achado e sinaliza trechos não localizados."""
    return [_verificar_item(achado, texto_documento) for achado in achados]


def aplicar_ancoragem_fora_escopo(
    praticas: list[PraticaForaEscopo],
    texto_documento: str,
) -> list[PraticaForaEscopo]:
    """Avalia a ancoragem de práticas fora do escopo e sinaliza trechos não localizados."""
    return [_verificar_item(pratica, texto_documento) for pratica in praticas]
