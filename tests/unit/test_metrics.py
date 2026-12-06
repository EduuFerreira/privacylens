"""Testes unitarios do modulo de metricas com mini conjuntos ficticios."""

from __future__ import annotations

from eval.metrics import (
    AnotacaoReferencia,
    avaliar_achados_ambos_modos,
    avaliar_achados_documento,
    avaliar_relatorio_zunzum,
    calcular_consistencia,
    calcular_estatisticas_latencia_tokens,
    calcular_metricas_classificacao,
    calcular_sobreposicao,
    calcular_taxa_sem_suporte,
    carregar_gabarito_zunzum,
)
from privacylens.domain.models import (
    Achado,
    MetadadosExecucao,
    PraticaForaEscopo,
    Relatorio,
    ScoreTransparencia,
)


def test_sobreposicao_e_matching_1_para_1() -> None:
    ref = AnotacaoReferencia(
        documento="doc.txt",
        categoria="compartilhamento_dados_terceiros",
        trecho="Podemos compartilhar seus dados pessoais com parceiros comerciais e anunciantes.",
    )
    achado_bom = Achado(
        categoria_id="compartilhamento_dados_terceiros",
        categoria_nome="Compartilhamento",
        trecho_original="compartilhar seus dados pessoais com parceiros comerciais e anunciantes",
        explicacao="Ok",
        ancorado=True,
    )
    achado_duplicado = Achado(
        categoria_id="compartilhamento_dados_terceiros",
        categoria_nome="Compartilhamento",
        trecho_original="compartilhar seus dados pessoais com parceiros comerciais",
        explicacao="Duplicado",
        ancorado=True,
    )
    achado_outra_cat = Achado(
        categoria_id="alteracao_unilateral_condicoes",
        categoria_nome="Alteracao",
        trecho_original="Podemos compartilhar seus dados pessoais com parceiros comerciais.",
        explicacao="Categoria trocada",
        ancorado=True,
    )

    assert calcular_sobreposicao(achado_bom.trecho_original, ref.trecho) > 0.8
    resultado = avaliar_achados_documento(
        [achado_bom, achado_duplicado, achado_outra_cat],
        [ref],
        limiar_sobreposicao=0.45,
    )
    assert resultado.tp == 1
    assert resultado.fp == 2
    assert resultado.fn == 0

    metricas = calcular_metricas_classificacao(resultado.tp, resultado.fp, resultado.fn)
    assert metricas["recall"] == 1.0
    assert metricas["precisao"] == round(1 / 3, 4)


def test_taxa_afirmacoes_sem_suporte() -> None:
    achados = [
        Achado(
            categoria_id="c1",
            categoria_nome="C1",
            trecho_original="trecho real",
            explicacao="ok",
            ancorado=True,
        ),
        Achado(
            categoria_id="c2",
            categoria_nome="C2",
            trecho_original="trecho inventado",
            explicacao="ops",
            ancorado=False,
        ),
    ]
    assert calcular_taxa_sem_suporte(achados) == 0.5
    assert calcular_taxa_sem_suporte([]) == 0.0


def test_consistencia_e_latencia_com_conjuntos_ficticios() -> None:
    ref = AnotacaoReferencia(
        documento="d1.txt",
        categoria="c1",
        trecho="alterar os termos sem aviso previo",
    )
    ach = Achado(
        categoria_id="c1",
        categoria_nome="C1",
        trecho_original="alterar os termos sem aviso previo",
        explicacao="ok",
        ancorado=True,
    )
    rel1 = Relatorio(
        resumo="R1",
        achados=[ach],
        situacao_categorias=[],
        score=ScoreTransparencia(pontuacao=85),
        metadados=MetadadosExecucao(modelo="m", versao_prompt="v2"),
    )
    rel2 = Relatorio(
        resumo="R2",
        achados=[],
        situacao_categorias=[],
        score=ScoreTransparencia(pontuacao=100),
        metadados=MetadadosExecucao(modelo="m", versao_prompt="v2"),
    )

    cons = calcular_consistencia([rel1, rel2], anotacoes=[ref], limiar_sobreposicao=0.5)
    assert cons["execucoes"] == 2
    assert cons["achados_min"] == 0
    assert cons["achados_max"] == 1
    assert cons["recall_min"] == 0.0
    assert cons["recall_max"] == 1.0
    assert cons["estabilidade_jaccard_media"] == 0.0

    perf = calcular_estatisticas_latencia_tokens(
        [
            {"latencia_ms": 100.0, "tokens_entrada": 50, "tokens_saida": 20, "tokens_total": 70, "em_cache": False},
            {"latencia_ms": 300.0, "tokens_entrada": 150, "tokens_saida": 40, "tokens_total": 190, "em_cache": False},
            {"latencia_ms": 200.0, "tokens_entrada": 100, "tokens_saida": 30, "tokens_total": 130, "em_cache": False},
            {"latencia_ms": 1.0, "tokens_entrada": 0, "tokens_saida": 0, "tokens_total": 0, "em_cache": True},
        ],
        ignorar_cache=True,
    )
    assert perf["n_chamadas"] == 3
    assert perf["latencia_mediana_ms"] == 200.0
    assert perf["latencia_min_ms"] == 100.0
    assert perf["latencia_max_ms"] == 300.0
    assert perf["tokens_total_medio"] == 130.0


def test_modos_estrito_e_tolerante_para_clausulas_adjacentes() -> None:
    refs = [
        AnotacaoReferencia(
            documento="z.txt",
            categoria="concessao_direitos_conteudo",
            trecho="3.2 Voce nos concede licenca mundial gratuita e irrevogavel para usar e modificar o conteudo.",
            clausula="3.2",
        ),
        AnotacaoReferencia(
            documento="z.txt",
            categoria="concessao_direitos_conteudo",
            trecho="3.3 Esta licenca continua valendo mesmo depois que voce apagar o conteudo ou encerrar a conta.",
            clausula="3.3",
        ),
    ]
    achado_agrupado = Achado(
        categoria_id="concessao_direitos_conteudo",
        categoria_nome="Direitos",
        trecho_original=(
            "3.2 Voce nos concede licenca mundial gratuita e irrevogavel para usar e modificar o conteudo. "
            "3.3 Esta licenca continua valendo mesmo depois que voce apagar o conteudo ou encerrar a conta."
        ),
        explicacao="Agrupou 3.2 e 3.3",
        ancorado=True,
    )

    ambos = avaliar_achados_ambos_modos([achado_agrupado], refs, limiar_sobreposicao=0.5)
    assert ambos["recall_estrito"] == 0.5
    assert ambos["precisao_estrito"] == 1.0
    assert ambos["recall_tolerante"] == 1.0
    assert ambos["precisao_tolerante"] == 1.0


def test_avaliar_relatorio_zunzum_e_taxa_sem_suporte_com_fora_escopo() -> None:
    from pathlib import Path

    gabarito = carregar_gabarito_zunzum(
        Path(__file__).resolve().parents[2] / "eval" / "dataset" / "zunzum.json"
    )
    assert len(gabarito["criticas"]) == 8

    achados = [
        Achado(
            categoria_id=ref.categoria,
            categoria_nome=ref.categoria,
            trecho_original=ref.trecho,
            explicacao="Ok",
            ancorado=True,
        )
        for ref in gabarito["criticas"][:7]
    ]
    # Adiciona achado em clausula limitrofe 10.4 (nao deve contar como controle grave)
    lim_10_4 = next(c for c in gabarito["limitrofes"] if c["clausula"] == "10.4")
    achados.append(
        Achado(
            categoria_id=str(lim_10_4["categoria"]),
            categoria_nome="Alteracao",
            trecho_original=str(lim_10_4["trecho"]),
            explicacao="Encerramento de conta",
            ancorado=True,
        )
    )
    fora_42 = next(c for c in gabarito["fora_do_escopo"] if c["clausula"] == "4.2")
    praticas = [
        PraticaForaEscopo(
            descricao="Analise automatica de mensagens privadas.",
            trecho_original=str(fora_42["trecho"]),
            ancorado=True,
        )
    ]

    relatorio = Relatorio(
        resumo="Resumo Zunzum",
        achados=achados,
        praticas_fora_escopo=praticas,
        situacao_categorias=[],
        score=ScoreTransparencia(pontuacao=25),
        metadados=MetadadosExecucao(modelo="m", versao_prompt="v3"),
    )

    res = avaliar_relatorio_zunzum(relatorio, gabarito, limiar_sobreposicao=0.5)
    assert res["recall_estrito"] == round(7 / 8, 4)
    assert res["falsos_positivos_controles"] == []
    assert res["achados_limitrofes"] == ["10.4"]
    assert res["fora_escopo_cobertas"] == ["4.2"]
    assert res["taxa_sem_suporte_total"] == 0.0
