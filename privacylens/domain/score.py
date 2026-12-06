"""Calculo puro do Score de Transparencia com pesos configuraveis."""

from __future__ import annotations

from collections import Counter
from typing import Any

from privacylens.domain.models import (
    Achado,
    Categoria,
    PenalidadeCategoria,
    ScoreTransparencia,
)


def calcular_score(
    achados: list[Achado],
    categorias: list[Categoria],
    config_pesos: dict[str, Any],
) -> ScoreTransparencia:
    """Calcula pontuacao de 0 a 100 com penalidade proporcional e teto por categoria."""
    pontuacao_maxima = int(config_pesos.get("pontuacao_maxima", 100))
    apenas_ancorados = bool(config_pesos.get("apenas_ancorados", True))
    peso_padrao = config_pesos.get("peso_padrao", {})
    penalidade_padrao = float(peso_padrao.get("penalidade_por_achado", 15.0))
    teto_padrao = float(peso_padrao.get("teto_penalidade", 30.0))
    pesos_por_categoria: dict[str, dict[str, Any]] = config_pesos.get("categorias", {})

    achados_validos = [a for a in achados if (a.ancorado or not apenas_ancorados)]
    contagem_por_cat = Counter(a.categoria_id for a in achados_validos)

    detalhes: list[PenalidadeCategoria] = []
    total_penalidades = 0.0

    for categoria in categorias:
        qtd = contagem_por_cat.get(categoria.id, 0)
        cfg_cat = pesos_por_categoria.get(categoria.id, {})
        penalidade_unitaria = float(cfg_cat.get("penalidade_por_achado", penalidade_padrao))
        teto = float(cfg_cat.get("teto_penalidade", teto_padrao))

        penalidade_aplicada = min(teto, qtd * penalidade_unitaria) if qtd > 0 else 0.0
        total_penalidades += penalidade_aplicada

        detalhes.append(
            PenalidadeCategoria(
                categoria_id=categoria.id,
                categoria_nome=categoria.nome,
                quantidade_achados_considerados=qtd,
                penalidade_aplicada=round(penalidade_aplicada, 2),
                teto_penalidade=round(teto, 2),
            )
        )

    pontuacao = max(0, min(pontuacao_maxima, round(pontuacao_maxima - total_penalidades)))

    return ScoreTransparencia(
        pontuacao=pontuacao,
        pontuacao_maxima=pontuacao_maxima,
        detalhes_por_categoria=detalhes,
    )
