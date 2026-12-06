"""Calculo de metricas da avaliacao experimental do PrivacyLens AI (Secao 7 e Ajuste 5)."""

from __future__ import annotations

import csv
import json
import re
import statistics
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from privacylens.domain.models import Achado, Categoria, PraticaForaEscopo, Relatorio


@dataclass(frozen=True)
class AnotacaoReferencia:
    """Linha de anotacao ouro do conjunto de avaliacao."""

    documento: str
    categoria: str
    trecho: str
    observacao: str = ""
    clausula: str = ""
    papel: str = "critica"


@dataclass(frozen=True)
class ResultadoMatchingDocumento:
    """Resultado do pareamento entre achados e anotacoes em um documento."""

    tp: int
    fp: int
    fn: int
    pares_casados: list[tuple[int, int, float]]
    total_achados: int
    total_anotado: int
    tp_achados: int = 0
    tp_anotacoes: int = 0
    modo: str = "estrito"


def carregar_anotacoes_csv(caminho: str | Path) -> list[AnotacaoReferencia]:
    """Carrega anotacoes no formato documento, categoria, trecho, observacao."""
    alvo = Path(caminho)
    anotacoes: list[AnotacaoReferencia] = []
    with alvo.open("r", encoding="utf-8", newline="") as arq:
        leitor = csv.DictReader(arq)
        for linha in leitor:
            doc = (linha.get("documento") or "").strip()
            cat = (linha.get("categoria") or "").strip()
            trecho = (linha.get("trecho") or "").strip()
            obs = (linha.get("observacao") or "").strip()
            if doc and cat and trecho:
                anotacoes.append(
                    AnotacaoReferencia(
                        documento=doc,
                        categoria=cat,
                        trecho=trecho,
                        observacao=obs,
                    )
                )
    return anotacoes


def carregar_gabarito_zunzum(caminho_json: str | Path) -> dict[str, Any]:
    """Carrega o gabarito estruturado por clausula do documento Zunzum (Apendice B)."""
    dados = json.loads(Path(caminho_json).read_text(encoding="utf-8"))
    clausulas = dados.get("clausulas", [])
    doc_nome = str(dados.get("documento", "zunzum.txt"))

    criticas: list[AnotacaoReferencia] = []
    controles: list[dict[str, Any]] = []
    limitrofes: list[dict[str, Any]] = []
    fora_escopo: list[dict[str, Any]] = []
    neutras: list[dict[str, Any]] = []

    for item in clausulas:
        papel = str(item.get("papel", "neutra"))
        if papel == "critica":
            criticas.append(
                AnotacaoReferencia(
                    documento=doc_nome,
                    categoria=str(item.get("categoria") or ""),
                    trecho=str(item.get("trecho") or ""),
                    observacao=f"Clausula {item.get('clausula', '')}",
                    clausula=str(item.get("clausula") or ""),
                    papel=papel,
                )
            )
        elif papel == "controle":
            controles.append(item)
        elif papel == "controle_limitrofe":
            limitrofes.append(item)
        elif papel == "fora_do_escopo":
            fora_escopo.append(item)
        else:
            neutras.append(item)

    return {
        "documento": doc_nome,
        "clausulas": clausulas,
        "criticas": criticas,
        "controles": controles,
        "limitrofes": limitrofes,
        "fora_do_escopo": fora_escopo,
        "neutras": neutras,
    }


def normalizar_tokens(texto: str) -> list[str]:
    """Normaliza Unicode, minusculas e extrai tokens alfanumericos para comparacao."""
    if not texto:
        return []
    normalizado = unicodedata.normalize("NFKC", texto).lower()
    return re.findall(r"[0-9a-zA-Z\u00c0-\u00ff]+", normalizado)


def calcular_sobreposicao(trecho_a: str, trecho_b: str) -> float:
    """Calcula coeficiente de sobreposicao (F1/Dice de tokens) entre dois trechos."""
    tokens_a = normalizar_tokens(trecho_a)
    tokens_b = normalizar_tokens(trecho_b)
    if not tokens_a or not tokens_b:
        return 0.0

    cont_a = Counter(tokens_a)
    cont_b = Counter(tokens_b)
    intersecao = sum((cont_a & cont_b).values())
    total = len(tokens_a) + len(tokens_b)
    return (2.0 * intersecao) / total if total > 0 else 0.0


def calcular_cobertura_anotacao(trecho_achado: str, trecho_anotacao: str) -> float:
    """Calcula qual fracao dos tokens da anotacao aparece contida no trecho do achado."""
    tokens_a = normalizar_tokens(trecho_achado)
    tokens_ref = normalizar_tokens(trecho_anotacao)
    if not tokens_a or not tokens_ref:
        return 0.0

    cont_a = Counter(tokens_a)
    cont_ref = Counter(tokens_ref)
    intersecao = sum((cont_a & cont_ref).values())
    return intersecao / len(tokens_ref)


def _avaliar_estrito(
    achados: list[Achado],
    anotacoes: list[AnotacaoReferencia],
    limiar_sobreposicao: float,
) -> ResultadoMatchingDocumento:
    candidatos: list[tuple[float, int, int]] = []
    for idx_a, achado in enumerate(achados):
        for idx_ref, ref in enumerate(anotacoes):
            if achado.categoria_id != ref.categoria:
                continue
            score = calcular_sobreposicao(achado.trecho_original, ref.trecho)
            if score >= limiar_sobreposicao:
                candidatos.append((score, idx_a, idx_ref))

    candidatos.sort(key=lambda item: item[0], reverse=True)

    achados_usados: set[int] = set()
    refs_usadas: set[int] = set()
    pares_casados: list[tuple[int, int, float]] = []

    for score, idx_a, idx_ref in candidatos:
        if idx_a in achados_usados or idx_ref in refs_usadas:
            continue
        achados_usados.add(idx_a)
        refs_usadas.add(idx_ref)
        pares_casados.append((idx_a, idx_ref, round(score, 4)))

    tp = len(pares_casados)
    fp = len(achados) - tp
    fn = len(anotacoes) - tp

    return ResultadoMatchingDocumento(
        tp=tp,
        fp=fp,
        fn=fn,
        pares_casados=pares_casados,
        total_achados=len(achados),
        total_anotado=len(anotacoes),
        tp_achados=tp,
        tp_anotacoes=tp,
        modo="estrito",
    )


def _avaliar_tolerante(
    achados: list[Achado],
    anotacoes: list[AnotacaoReferencia],
    limiar_sobreposicao: float,
) -> ResultadoMatchingDocumento:
    """Permite que um achado cubra clausulas adjacentes da mesma categoria."""
    refs_por_cat: dict[str, list[int]] = {}
    for idx_ref, ref in enumerate(anotacoes):
        refs_por_cat.setdefault(ref.categoria, []).append(idx_ref)

    # Candidatos: (tamanho_bloco, score_combinado, idx_a, lista_indices_ref)
    candidatos: list[tuple[int, float, int, list[int]]] = []
    for idx_a, achado in enumerate(achados):
        indices_cat = refs_por_cat.get(achado.categoria_id, [])
        if not indices_cat:
            continue
        n_cat = len(indices_cat)
        for ini in range(n_cat):
            for fim in range(ini, n_cat):
                bloco = indices_cat[ini : fim + 1]
                if len(bloco) == 1:
                    ref = anotacoes[bloco[0]]
                    score = calcular_sobreposicao(achado.trecho_original, ref.trecho)
                    if score >= limiar_sobreposicao:
                        candidatos.append((1, score, idx_a, bloco))
                else:
                    coberturas = [
                        calcular_cobertura_anotacao(achado.trecho_original, anotacoes[i].trecho)
                        for i in bloco
                    ]
                    if not all(c >= limiar_sobreposicao for c in coberturas):
                        continue
                    texto_bloco = " ".join(anotacoes[i].trecho for i in bloco)
                    score_comb = calcular_sobreposicao(achado.trecho_original, texto_bloco)
                    if score_comb >= limiar_sobreposicao:
                        candidatos.append((len(bloco), score_comb, idx_a, bloco))

    candidatos.sort(key=lambda item: (item[0], item[1]), reverse=True)

    achados_usados: set[int] = set()
    refs_usadas: set[int] = set()
    pares_casados: list[tuple[int, int, float]] = []

    for _, score_comb, idx_a, bloco in candidatos:
        if idx_a in achados_usados:
            continue
        if any(idx_ref in refs_usadas for idx_ref in bloco):
            continue
        achados_usados.add(idx_a)
        for idx_ref in bloco:
            refs_usadas.add(idx_ref)
            pares_casados.append((idx_a, idx_ref, round(score_comb, 4)))

    tp_anotacoes = len(refs_usadas)
    tp_achados = len(achados_usados)
    fp = len(achados) - tp_achados
    fn = len(anotacoes) - tp_anotacoes

    return ResultadoMatchingDocumento(
        tp=tp_anotacoes,
        fp=fp,
        fn=fn,
        pares_casados=pares_casados,
        total_achados=len(achados),
        total_anotado=len(anotacoes),
        tp_achados=tp_achados,
        tp_anotacoes=tp_anotacoes,
        modo="tolerante",
    )


def avaliar_achados_documento(
    achados: list[Achado],
    anotacoes: list[AnotacaoReferencia],
    limiar_sobreposicao: float = 0.5,
    modo: str = "estrito",
) -> ResultadoMatchingDocumento:
    """Pareia achados e anotacoes no modo 'estrito' (1-para-1) ou 'tolerante' (blocos)."""
    if modo == "estrito":
        return _avaliar_estrito(achados, anotacoes, limiar_sobreposicao)
    if modo == "tolerante":
        return _avaliar_tolerante(achados, anotacoes, limiar_sobreposicao)
    raise ValueError(f"Modo de avaliacao invalido: '{modo}'. Use 'estrito' ou 'tolerante'.")


def calcular_metricas_classificacao(tp: int, fp: int, fn: int) -> dict[str, float]:
    """Calcula recall, precisao e F1 a partir das contagens globais."""
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    precisao = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    f1 = (2.0 * precisao * recall / (precisao + recall)) if (precisao + recall) > 0 else 0.0
    return {
        "recall": round(recall, 4),
        "precisao": round(precisao, 4),
        "f1": round(f1, 4),
    }


def calcular_metricas_matching(resultado: ResultadoMatchingDocumento) -> dict[str, float]:
    """Calcula recall, precisao e F1 considerando tp_anotacoes (recall) e tp_achados (precisao)."""
    recall = (
        resultado.tp_anotacoes / resultado.total_anotado
        if resultado.total_anotado > 0
        else 0.0
    )
    precisao = (
        resultado.tp_achados / resultado.total_achados
        if resultado.total_achados > 0
        else 0.0
    )
    f1 = (2.0 * precisao * recall / (precisao + recall)) if (precisao + recall) > 0 else 0.0
    return {
        "recall": round(recall, 4),
        "precisao": round(precisao, 4),
        "f1": round(f1, 4),
    }


def avaliar_achados_ambos_modos(
    achados: list[Achado],
    anotacoes: list[AnotacaoReferencia],
    limiar_sobreposicao: float = 0.5,
) -> dict[str, Any]:
    """Retorna metricas consolidadas nos modos estrito (principal) e tolerante (complementar)."""
    res_est = avaliar_achados_documento(achados, anotacoes, limiar_sobreposicao, modo="estrito")
    res_tol = avaliar_achados_documento(achados, anotacoes, limiar_sobreposicao, modo="tolerante")
    m_est = calcular_metricas_matching(res_est)
    m_tol = calcular_metricas_matching(res_tol)
    return {
        "tp_estrito": res_est.tp_anotacoes,
        "fp_estrito": res_est.fp,
        "fn_estrito": res_est.fn,
        "recall_estrito": m_est["recall"],
        "precisao_estrito": m_est["precisao"],
        "f1_estrito": m_est["f1"],
        "tp_tolerante_anotacoes": res_tol.tp_anotacoes,
        "tp_tolerante_achados": res_tol.tp_achados,
        "fp_tolerante": res_tol.fp,
        "fn_tolerante": res_tol.fn,
        "recall_tolerante": m_tol["recall"],
        "precisao_tolerante": m_tol["precisao"],
        "f1_tolerante": m_tol["f1"],
    }


def calcular_taxa_sem_suporte(
    achados: Sequence[Achado],
    praticas_fora_escopo: Sequence[PraticaForaEscopo] | None = None,
) -> float:
    """Proporcao de itens cujo trecho nao foi localizado literalmente no documento."""
    itens: list[Achado | PraticaForaEscopo] = list(achados)
    if praticas_fora_escopo:
        itens.extend(praticas_fora_escopo)
    if not itens:
        return 0.0
    sem_suporte = sum(1 for item in itens if not item.ancorado)
    return round(sem_suporte / len(itens), 4)


def avaliar_por_categoria(
    achados_por_doc: dict[str, list[Achado]],
    anotacoes_por_doc: dict[str, list[AnotacaoReferencia]],
    categorias: list[Categoria],
    limiar_sobreposicao: float = 0.5,
) -> list[dict[str, Any]]:
    """Calcula metricas estritas e tolerantes por categoria."""
    linhas: list[dict[str, Any]] = []
    todos_docs = sorted(set(achados_por_doc) | set(anotacoes_por_doc))

    for cat in categorias:
        tp_est = fp_est = fn_est = 0
        tp_tol_anot = tp_tol_ach = total_ach = total_anot = 0
        achados_cat_todos: list[Achado] = []

        for doc in todos_docs:
            achados_cat = [a for a in achados_por_doc.get(doc, []) if a.categoria_id == cat.id]
            refs_cat = [r for r in anotacoes_por_doc.get(doc, []) if r.categoria == cat.id]
            achados_cat_todos.extend(achados_cat)

            res_e = avaliar_achados_documento(achados_cat, refs_cat, limiar_sobreposicao, modo="estrito")
            res_t = avaliar_achados_documento(achados_cat, refs_cat, limiar_sobreposicao, modo="tolerante")

            tp_est += res_e.tp_anotacoes
            fp_est += res_e.fp
            fn_est += res_e.fn
            tp_tol_anot += res_t.tp_anotacoes
            tp_tol_ach += res_t.tp_achados
            total_ach += len(achados_cat)
            total_anot += len(refs_cat)

        m_est = calcular_metricas_classificacao(tp_est, fp_est, fn_est)
        recall_tol = tp_tol_anot / total_anot if total_anot > 0 else 0.0
        precisao_tol = tp_tol_ach / total_ach if total_ach > 0 else 0.0
        f1_tol = (
            (2.0 * precisao_tol * recall_tol / (precisao_tol + recall_tol))
            if (precisao_tol + recall_tol) > 0
            else 0.0
        )

        linhas.append(
            {
                "categoria_id": cat.id,
                "categoria_nome": cat.nome,
                "tp": tp_est,
                "fp": fp_est,
                "fn": fn_est,
                "recall": m_est["recall"],
                "recall_tolerante": round(recall_tol, 4),
                "precisao": m_est["precisao"],
                "precisao_tolerante": round(precisao_tol, 4),
                "f1": m_est["f1"],
                "f1_tolerante": round(f1_tol, 4),
                "taxa_sem_suporte": calcular_taxa_sem_suporte(achados_cat_todos),
            }
        )
    return linhas


def avaliar_relatorio_zunzum(
    relatorio: Relatorio,
    gabarito: dict[str, Any],
    limiar_sobreposicao: float = 0.5,
) -> dict[str, Any]:
    """Avalia um Relatorio contra o gabarito por clausula do Zunzum (Apendice B)."""
    criticas: list[AnotacaoReferencia] = gabarito["criticas"]

    controles_encontrados: list[str] = []
    limitrofes_encontrados: list[str] = []
    neutras_encontradas: list[str] = []
    indices_nao_criticos: set[int] = set()

    for idx_a, achado in enumerate(relatorio.achados):
        melhor_crit = max(
            (
                calcular_sobreposicao(achado.trecho_original, ref.trecho)
                for ref in criticas
                if ref.categoria == achado.categoria_id
            ),
            default=0.0,
        )
        melhor_ctrl = max(
            (
                (calcular_sobreposicao(achado.trecho_original, str(c["trecho"])), str(c["clausula"]))
                for c in gabarito["controles"]
            ),
            default=(0.0, ""),
        )
        melhor_lim = max(
            (
                (calcular_sobreposicao(achado.trecho_original, str(c["trecho"])), str(c["clausula"]))
                for c in gabarito["limitrofes"]
            ),
            default=(0.0, ""),
        )
        melhor_neu = max(
            (
                (calcular_sobreposicao(achado.trecho_original, str(c["trecho"])), str(c["clausula"]))
                for c in gabarito["neutras"]
            ),
            default=(0.0, ""),
        )

        melhor_nao_crit = max(melhor_ctrl[0], melhor_lim[0], melhor_neu[0])
        if melhor_nao_crit >= limiar_sobreposicao and melhor_nao_crit > melhor_crit + 0.1:
            indices_nao_criticos.add(idx_a)
            if melhor_ctrl[0] == melhor_nao_crit:
                controles_encontrados.append(melhor_ctrl[1])
            elif melhor_lim[0] == melhor_nao_crit:
                limitrofes_encontrados.append(melhor_lim[1])
            else:
                neutras_encontradas.append(melhor_neu[1])

    achados_para_criticas = [
        ach for idx_a, ach in enumerate(relatorio.achados) if idx_a not in indices_nao_criticos
    ]
    res_est = avaliar_achados_documento(
        achados_para_criticas, criticas, limiar_sobreposicao=limiar_sobreposicao, modo="estrito"
    )
    res_tol = avaliar_achados_documento(
        achados_para_criticas, criticas, limiar_sobreposicao=limiar_sobreposicao, modo="tolerante"
    )
    total_achados = len(relatorio.achados)
    total_anotado = len(criticas)

    recall_estrito = res_est.tp_anotacoes / total_anotado if total_anotado > 0 else 0.0
    precisao_estrito = res_est.tp_achados / total_achados if total_achados > 0 else 0.0
    f1_estrito = (
        (2.0 * precisao_estrito * recall_estrito / (precisao_estrito + recall_estrito))
        if (precisao_estrito + recall_estrito) > 0
        else 0.0
    )

    recall_tolerante = res_tol.tp_anotacoes / total_anotado if total_anotado > 0 else 0.0
    precisao_tolerante = res_tol.tp_achados / total_achados if total_achados > 0 else 0.0
    f1_tolerante = (
        (2.0 * precisao_tolerante * recall_tolerante / (precisao_tolerante + recall_tolerante))
        if (precisao_tolerante + recall_tolerante) > 0
        else 0.0
    )

    clausulas_criticas_cobertas = sorted(
        criticas[idx_ref].clausula for _, idx_ref, _ in res_est.pares_casados
    )
    fp_estrito = total_achados - res_est.tp_achados
    fp_graves = max(0, fp_estrito - len(limitrofes_encontrados))

    fora_cobertas: list[str] = []
    for item in gabarito["fora_do_escopo"]:
        trecho_ref = str(item["trecho"])
        if any(
            p.ancorado and calcular_sobreposicao(p.trecho_original, trecho_ref) >= limiar_sobreposicao
            for p in relatorio.praticas_fora_escopo
        ):
            fora_cobertas.append(str(item["clausula"]))

    return {
        "tp_estrito": res_est.tp_anotacoes,
        "fp_estrito": fp_estrito,
        "fp_graves": fp_graves,
        "fn_estrito": res_est.fn,
        "recall_estrito": round(recall_estrito, 4),
        "precisao_estrito": round(precisao_estrito, 4),
        "f1_estrito": round(f1_estrito, 4),
        "tp_tolerante_anotacoes": res_tol.tp_anotacoes,
        "tp_tolerante_achados": res_tol.tp_achados,
        "fp_tolerante": total_achados - res_tol.tp_achados,
        "fn_tolerante": res_tol.fn,
        "recall_tolerante": round(recall_tolerante, 4),
        "precisao_tolerante": round(precisao_tolerante, 4),
        "f1_tolerante": round(f1_tolerante, 4),
        "clausulas_criticas_cobertas": clausulas_criticas_cobertas,
        "falsos_positivos_controles": sorted(controles_encontrados),
        "achados_limitrofes": sorted(limitrofes_encontrados),
        "achados_neutros": sorted(neutras_encontradas),
        "fora_escopo_cobertas": sorted(fora_cobertas),
        "taxa_sem_suporte_achados": calcular_taxa_sem_suporte(relatorio.achados),
        "taxa_sem_suporte_total": calcular_taxa_sem_suporte(
            relatorio.achados, relatorio.praticas_fora_escopo
        ),
        "score_transparencia": relatorio.score.pontuacao,
    }


def calcular_consistencia(
    relatorios: list[Relatorio],
    anotacoes: list[AnotacaoReferencia] | None = None,
    limiar_sobreposicao: float = 0.5,
) -> dict[str, Any]:
    """Mede variacao de achados, recall (estrito e tolerante), score e estabilidade Jaccard."""
    if not relatorios:
        return {
            "execucoes": 0,
            "achados_min": 0,
            "achados_max": 0,
            "achados_media": 0.0,
            "achados_desvio": 0.0,
            "score_min": 0,
            "score_max": 0,
            "score_media": 0.0,
            "score_desvio": 0.0,
            "recall_min": 0.0,
            "recall_max": 0.0,
            "recall_media": 0.0,
            "recall_desvio": 0.0,
            "recall_tolerante_min": 0.0,
            "recall_tolerante_max": 0.0,
            "recall_tolerante_media": 0.0,
            "estabilidade_jaccard_media": 0.0,
        }

    qtds = [len(r.achados) for r in relatorios]
    scores = [r.score.pontuacao for r in relatorios]

    recalls_est: list[float] = []
    recalls_tol: list[float] = []
    if anotacoes:
        for rel in relatorios:
            ambos = avaliar_achados_ambos_modos(rel.achados, anotacoes, limiar_sobreposicao)
            recalls_est.append(ambos["recall_estrito"])
            recalls_tol.append(ambos["recall_tolerante"])

    conjuntos: list[set[tuple[str, str]]] = []
    for rel in relatorios:
        assinaturas = {
            (a.categoria_id, " ".join(normalizar_tokens(a.trecho_original)))
            for a in rel.achados
        }
        conjuntos.append(assinaturas)

    jaccards: list[float] = []
    for i in range(len(conjuntos)):
        for j in range(i + 1, len(conjuntos)):
            uniao = conjuntos[i] | conjuntos[j]
            if not uniao:
                jaccards.append(1.0)
            else:
                jaccards.append(len(conjuntos[i] & conjuntos[j]) / len(uniao))

    return {
        "execucoes": len(relatorios),
        "achados_min": min(qtds),
        "achados_max": max(qtds),
        "achados_media": round(statistics.mean(qtds), 4),
        "achados_desvio": round(statistics.stdev(qtds), 4) if len(qtds) > 1 else 0.0,
        "score_min": min(scores),
        "score_max": max(scores),
        "score_media": round(statistics.mean(scores), 4),
        "score_desvio": round(statistics.stdev(scores), 4) if len(scores) > 1 else 0.0,
        "recall_min": round(min(recalls_est), 4) if recalls_est else 0.0,
        "recall_max": round(max(recalls_est), 4) if recalls_est else 0.0,
        "recall_media": round(statistics.mean(recalls_est), 4) if recalls_est else 0.0,
        "recall_desvio": round(statistics.stdev(recalls_est), 4) if len(recalls_est) > 1 else 0.0,
        "recall_tolerante_min": round(min(recalls_tol), 4) if recalls_tol else 0.0,
        "recall_tolerante_max": round(max(recalls_tol), 4) if recalls_tol else 0.0,
        "recall_tolerante_media": round(statistics.mean(recalls_tol), 4) if recalls_tol else 0.0,
        "estabilidade_jaccard_media": round(statistics.mean(jaccards), 4) if jaccards else 1.0,
    }


def calcular_estatisticas_latencia_tokens(
    registros: list[dict[str, Any]],
    ignorar_cache: bool = True,
) -> dict[str, float]:
    """Calcula mediana e extremos de latencia, espera, tentativas e media de tokens."""
    filtrados = [
        r for r in registros if (not ignorar_cache or not r.get("em_cache", False))
    ]
    if not filtrados:
        return {
            "n_chamadas": 0,
            "latencia_mediana_ms": 0.0,
            "latencia_min_ms": 0.0,
            "latencia_max_ms": 0.0,
            "latencia_chamada_mediana_ms": 0.0,
            "latencia_chamada_min_ms": 0.0,
            "latencia_chamada_max_ms": 0.0,
            "tentativas_media": 0.0,
            "tempo_espera_total_s": 0.0,
            "tokens_entrada_medio": 0.0,
            "tokens_saida_medio": 0.0,
            "tokens_raciocinio_medio": 0.0,
            "tokens_total_medio": 0.0,
        }

    latencias = [float(r.get("latencia_ms", 0.0)) for r in filtrados]
    latencias_chamada = [
        float(r.get("latencia_chamada_ms") or r.get("latencia_ms", 0.0)) for r in filtrados
    ]
    tentativas = [int(r.get("tentativas_llm", 1)) for r in filtrados]
    esperas = [float(r.get("tempo_espera_segundos", 0.0)) for r in filtrados]
    tok_in = [int(r.get("tokens_entrada", 0)) for r in filtrados]
    tok_out = [int(r.get("tokens_saida", 0)) for r in filtrados]
    tok_rac = [int(r.get("tokens_raciocinio", 0)) for r in filtrados]
    tok_tot = [int(r.get("tokens_total", 0)) for r in filtrados]

    return {
        "n_chamadas": len(filtrados),
        "latencia_mediana_ms": round(statistics.median(latencias), 2),
        "latencia_min_ms": round(min(latencias), 2),
        "latencia_max_ms": round(max(latencias), 2),
        "latencia_chamada_mediana_ms": round(statistics.median(latencias_chamada), 2),
        "latencia_chamada_min_ms": round(min(latencias_chamada), 2),
        "latencia_chamada_max_ms": round(max(latencias_chamada), 2),
        "tentativas_media": round(statistics.mean(tentativas), 2),
        "tempo_espera_total_s": round(sum(esperas), 3),
        "tokens_entrada_medio": round(statistics.mean(tok_in), 2),
        "tokens_saida_medio": round(statistics.mean(tok_out), 2),
        "tokens_raciocinio_medio": round(statistics.mean(tok_rac), 2),
        "tokens_total_medio": round(statistics.mean(tok_tot), 2),
    }


def resumir_likert(caminho_csv: str | Path) -> dict[str, dict[str, float]]:
    """Agrega respostas da escala Likert (1 a 5) quando preenchidas pelo grupo."""
    colunas = [
        "compreensao_trecho",
        "clareza_sintese",
        "adequacao_linguagem",
        "relevancia",
        "completude",
    ]
    df = pd.read_csv(caminho_csv)
    if df.empty:
        return {}

    resumo: dict[str, dict[str, float]] = {}
    for col in colunas:
        if col not in df.columns:
            continue
        serie = pd.to_numeric(df[col], errors="coerce").dropna()
        if serie.empty:
            continue
        resumo[col] = {
            "n": int(serie.count()),
            "media": round(float(serie.mean()), 2),
            "mediana": round(float(serie.median()), 2),
            "desvio": round(float(serie.std(ddof=1)), 2) if len(serie) > 1 else 0.0,
        }
    return resumo
