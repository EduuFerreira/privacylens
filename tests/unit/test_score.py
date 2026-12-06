"""Testes unitarios do calculo puro do Score de Transparencia."""

from __future__ import annotations

from privacylens.domain.models import Achado, Categoria
from privacylens.domain.score import calcular_score


def test_score_sem_achados_retorna_pontuacao_maxima(categorias_padrao: list[Categoria]) -> None:
    pesos = {
        "pontuacao_maxima": 100,
        "apenas_ancorados": True,
        "peso_padrao": {"penalidade_por_achado": 15, "teto_penalidade": 30},
        "categorias": {
            "compartilhamento_dados_terceiros": {"penalidade_por_achado": 15, "teto_penalidade": 35},
            "concessao_direitos_conteudo": {"penalidade_por_achado": 15, "teto_penalidade": 35},
            "alteracao_unilateral_condicoes": {"penalidade_por_achado": 15, "teto_penalidade": 30},
        },
    }

    score = calcular_score([], categorias_padrao, pesos)
    assert score.pontuacao == 100
    assert all(d.penalidade_aplicada == 0.0 for d in score.detalhes_por_categoria)


def test_score_aplica_penalidade_proporcional_e_respeita_teto(
    categorias_padrao: list[Categoria],
) -> None:
    pesos = {
        "pontuacao_maxima": 100,
        "apenas_ancorados": True,
        "categorias": {
            "compartilhamento_dados_terceiros": {"penalidade_por_achado": 15, "teto_penalidade": 35},
            "concessao_direitos_conteudo": {"penalidade_por_achado": 15, "teto_penalidade": 35},
            "alteracao_unilateral_condicoes": {"penalidade_por_achado": 15, "teto_penalidade": 30},
        },
    }
    achados = [
        Achado(
            categoria_id="compartilhamento_dados_terceiros",
            categoria_nome="Compartilhamento",
            trecho_original=f"trecho {i}",
            explicacao="explicacao",
            ancorado=True,
        )
        for i in range(4)  # 4 * 15 = 60, mas o teto da categoria e 35
    ]

    score = calcular_score(achados, categorias_padrao, pesos)
    assert score.pontuacao == 65
    det_comp = next(
        d for d in score.detalhes_por_categoria if d.categoria_id == "compartilhamento_dados_terceiros"
    )
    assert det_comp.penalidade_aplicada == 35.0


def test_score_ignora_nao_ancorados_quando_configurado(
    categorias_padrao: list[Categoria],
) -> None:
    pesos = {
        "pontuacao_maxima": 100,
        "apenas_ancorados": True,
        "categorias": {
            "compartilhamento_dados_terceiros": {"penalidade_por_achado": 20, "teto_penalidade": 40},
        },
    }
    achados = [
        Achado(
            categoria_id="compartilhamento_dados_terceiros",
            categoria_nome="Compartilhamento",
            trecho_original="trecho inventado",
            explicacao="explicacao",
            ancorado=False,
        )
    ]

    score = calcular_score(achados, categorias_padrao, pesos)
    assert score.pontuacao == 100


def test_score_documenta_comportamento_atual_2_1_2_e_zeramento(
    categorias_padrao: list[Categoria],
) -> None:
    """Documenta o comportamento atual: 2, 1 e 2 achados -> 25; tetos atingidos -> 0."""
    pesos = {
        "pontuacao_maxima": 100,
        "apenas_ancorados": True,
        "categorias": {
            "compartilhamento_dados_terceiros": {"penalidade_por_achado": 15, "teto_penalidade": 35},
            "concessao_direitos_conteudo": {"penalidade_por_achado": 15, "teto_penalidade": 35},
            "alteracao_unilateral_condicoes": {"penalidade_por_achado": 15, "teto_penalidade": 30},
        },
    }

    def _fazer(cat_id: str, qtd: int) -> list[Achado]:
        return [
            Achado(
                categoria_id=cat_id,
                categoria_nome=cat_id,
                trecho_original=f"trecho {cat_id} {i}",
                explicacao="explicacao",
                ancorado=True,
            )
            for i in range(qtd)
        ]

    achados_2_1_2 = (
        _fazer("compartilhamento_dados_terceiros", 2)
        + _fazer("concessao_direitos_conteudo", 1)
        + _fazer("alteracao_unilateral_condicoes", 2)
    )
    score_25 = calcular_score(achados_2_1_2, categorias_padrao, pesos)
    assert score_25.pontuacao == 25

    achados_tetos = (
        _fazer("compartilhamento_dados_terceiros", 3)
        + _fazer("concessao_direitos_conteudo", 3)
        + _fazer("alteracao_unilateral_condicoes", 2)
    )
    score_zero = calcular_score(achados_tetos, categorias_padrao, pesos)
    assert score_zero.pontuacao == 0
