"""Script de avaliacao reproduzivel usando o mesmo AnalisadorService do aplicativo."""

from __future__ import annotations

import argparse
from collections import defaultdict
import os
from pathlib import Path
import sys
from typing import Any

import httpx
import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from app import (
    DIRETORIO_RAIZ,
    carregar_categorias,
    carregar_configuracao,
    criar_servico,
)
from eval.metrics import (
    AnotacaoReferencia,
    avaliar_achados_ambos_modos,
    avaliar_achados_documento,
    avaliar_por_categoria,
    avaliar_relatorio_zunzum,
    calcular_consistencia,
    calcular_estatisticas_latencia_tokens,
    calcular_metricas_classificacao,
    calcular_taxa_sem_suporte,
    carregar_anotacoes_csv,
    carregar_gabarito_zunzum,
    resumir_likert,
)
from privacylens.adapters.fake_client import FakeClient
from privacylens.adapters.web_fetcher import WebFetcher
from privacylens.application.analyzer import AnalisadorService
from privacylens.application.prompt_builder import MARCADOR_FIM, MARCADOR_INICIO
from privacylens.domain.models import Categoria, PrivacyLensError, Relatorio

DIR_DOCUMENTOS = DIRETORIO_RAIZ / "eval" / "dataset" / "documentos"
ARQ_ANOTACOES = DIRETORIO_RAIZ / "eval" / "dataset" / "anotacoes.csv"
ARQ_ZUNZUM_TXT = DIRETORIO_RAIZ / "eval" / "dataset" / "zunzum.txt"
ARQ_ZUNZUM_JSON = DIRETORIO_RAIZ / "eval" / "dataset" / "zunzum.json"
DIR_RESULTADOS = DIRETORIO_RAIZ / "eval" / "resultados"
ARQ_LIKERT = DIRETORIO_RAIZ / "eval" / "likert_respostas_template.csv"


def _carregar_documentos(
    conjunto: str = "todos",
) -> tuple[dict[str, str], dict[str, list[AnotacaoReferencia]], dict[str, Any] | None]:
    documentos: dict[str, str] = {}
    anotacoes_por_doc: dict[str, list[AnotacaoReferencia]] = defaultdict(list)
    gabarito_zunzum: dict[str, Any] | None = None

    if conjunto in ("padrao", "todos"):
        for caminho in sorted(DIR_DOCUMENTOS.glob("*.txt")):
            documentos[caminho.name] = caminho.read_text(encoding="utf-8")
        for anot in carregar_anotacoes_csv(ARQ_ANOTACOES):
            anotacoes_por_doc[anot.documento].append(anot)

    if conjunto in ("zunzum", "todos") and ARQ_ZUNZUM_TXT.exists() and ARQ_ZUNZUM_JSON.exists():
        gabarito_zunzum = carregar_gabarito_zunzum(ARQ_ZUNZUM_JSON)
        documentos["zunzum.txt"] = ARQ_ZUNZUM_TXT.read_text(encoding="utf-8")
        anotacoes_por_doc["zunzum.txt"] = list(gabarito_zunzum["criticas"])

    return documentos, anotacoes_por_doc, gabarito_zunzum


def _criar_cliente_simulado(
    anotacoes_por_doc: dict[str, list[AnotacaoReferencia]],
    documentos: dict[str, str],
    versao_prompt: str,
    gabarito_zunzum: dict[str, Any] | None = None,
) -> FakeClient:
    """Simulador offline deterministico para validar o pipeline completo sem API."""
    mapa_por_conteudo = {texto.strip(): nome for nome, texto in documentos.items()}

    def responder(prompt: str, schema: type) -> dict[str, Any]:
        del schema
        texto = prompt
        if MARCADOR_INICIO in prompt and MARCADOR_FIM in prompt:
            texto = prompt.split(MARCADOR_INICIO, 1)[1].split(MARCADOR_FIM, 1)[0].strip()

        nome_doc = mapa_por_conteudo.get(texto, "")
        refs = anotacoes_por_doc.get(nome_doc, [])
        achados = []
        praticas_fora = []

        if nome_doc == "zunzum.txt" and versao_prompt == "v2":
            # Simula o comportamento observado no relatorio (5/8 no estrito; 3.2+3.3 agrupado)
            for ref in refs:
                if ref.clausula in ("3.3", "5.3", "10.3"):
                    continue
                trecho = ref.trecho
                if ref.clausula == "3.2":
                    ref_33 = next((r for r in refs if r.clausula == "3.3"), None)
                    if ref_33:
                        trecho = f"{ref.trecho}\n\n{ref_33.trecho}"
                achados.append(
                    {
                        "categoria_id": ref.categoria,
                        "trecho_original": trecho,
                        "explicacao": f"[Simulacao {versao_prompt}] Clausula {ref.clausula}.",
                        "observacao_limitacao": None,
                    }
                )
        else:
            for idx, ref in enumerate(refs):
                if versao_prompt == "v1" and nome_doc == "doc_04.txt" and idx == len(refs) - 1:
                    continue
                achados.append(
                    {
                        "categoria_id": ref.categoria,
                        "trecho_original": ref.trecho,
                        "explicacao": f"[Simulacao {versao_prompt}] Clausula ligada a {ref.categoria}.",
                        "observacao_limitacao": None,
                    }
                )

        if nome_doc == "zunzum.txt" and versao_prompt == "v3" and gabarito_zunzum:
            for item in gabarito_zunzum["fora_do_escopo"]:
                praticas_fora.append(
                    {
                        "descricao": f"Pratica fora das categorias (clausula {item['clausula']}).",
                        "trecho_original": item["trecho"],
                    }
                )

        obs = (
            ["Documento fora do conjunto padrao ou em outro idioma (simulacao offline)."]
            if not nome_doc
            else []
        )

        return {
            "resumo": f"Resumo simulado ({versao_prompt}) para {nome_doc or 'documento externo'}.",
            "achados": achados,
            "praticas_fora_escopo": praticas_fora,
            "observacoes_gerais": obs,
        }

    return FakeClient(
        respostas=responder,
        modelo=f"simulado-{versao_prompt}",
        tokens_entrada=350,
        tokens_saida=140,
        latencia_ms=18.0 if versao_prompt == "v1" else 22.0,
    )


def _executar_conjunto(
    nome_abordagem: str,
    servico: AnalisadorService,
    documentos: dict[str, str],
    anotacoes_por_doc: dict[str, list[AnotacaoReferencia]],
    categorias: list[Categoria],
    limiar: float,
    gabarito_zunzum: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None]:
    achados_por_doc: dict[str, list[Any]] = {}
    linhas_doc: list[dict[str, Any]] = []
    registros_exec: list[dict[str, Any]] = []
    tp_est = fp_est = fn_est = 0
    tp_tol_anot = tp_tol_ach = total_ach = total_anot = 0
    todos_achados = []
    todas_fora_escopo = []
    resumo_zunzum: dict[str, Any] | None = None

    for doc_nome, texto in documentos.items():
        relatorio: Relatorio = servico.analisar_texto(texto, origem="arquivo")
        achados_por_doc[doc_nome] = relatorio.achados
        todos_achados.extend(relatorio.achados)
        todas_fora_escopo.extend(relatorio.praticas_fora_escopo)

        refs = anotacoes_por_doc.get(doc_nome, [])
        res_est = avaliar_achados_documento(
            relatorio.achados, refs, limiar_sobreposicao=limiar, modo="estrito"
        )
        res_tol = avaliar_achados_documento(
            relatorio.achados, refs, limiar_sobreposicao=limiar, modo="tolerante"
        )
        ambos = avaliar_achados_ambos_modos(relatorio.achados, refs, limiar_sobreposicao=limiar)

        tp_est += res_est.tp_anotacoes
        fp_est += res_est.fp
        fn_est += res_est.fn
        tp_tol_anot += res_tol.tp_anotacoes
        tp_tol_ach += res_tol.tp_achados
        total_ach += len(relatorio.achados)
        total_anot += len(refs)

        if doc_nome == "zunzum.txt" and gabarito_zunzum is not None:
            resumo_zunzum = {
                "abordagem": nome_abordagem,
                **avaliar_relatorio_zunzum(relatorio, gabarito_zunzum, limiar_sobreposicao=limiar),
            }

        meta = relatorio.metadados
        reg = {
            "latencia_ms": meta.latencia_ms,
            "latencia_chamada_ms": meta.latencia_chamada_ms,
            "tentativas_llm": meta.tentativas_llm,
            "tempo_espera_segundos": meta.tempo_espera_segundos,
            "tokens_entrada": meta.tokens_entrada,
            "tokens_saida": meta.tokens_saida,
            "tokens_raciocinio": meta.tokens_raciocinio,
            "tokens_total": meta.tokens_total,
            "em_cache": meta.em_cache,
        }
        registros_exec.append(reg)

        linhas_doc.append(
            {
                "abordagem": nome_abordagem,
                "documento": doc_nome,
                "modelo": meta.modelo,
                "versao_prompt": meta.versao_prompt,
                "nivel_raciocinio": meta.nivel_raciocinio or "",
                "score_transparencia": relatorio.score.pontuacao,
                "total_anotado": len(refs),
                "total_achados": len(relatorio.achados),
                "total_fora_escopo": len(relatorio.praticas_fora_escopo),
                "tp": res_est.tp_anotacoes,
                "fp": res_est.fp,
                "fn": res_est.fn,
                # Sem anotacoes o recall e indefinido; sem achados a precisao e indefinida
                # (vazio no CSV em vez de 0.0, que seria lido como falha do sistema).
                "recall": ambos["recall_estrito"] if refs else None,
                "recall_tolerante": ambos["recall_tolerante"] if refs else None,
                "precisao": ambos["precisao_estrito"] if relatorio.achados else None,
                "f1": ambos["f1_estrito"] if (refs and relatorio.achados) else None,
                "f1_tolerante": ambos["f1_tolerante"] if (refs and relatorio.achados) else None,
                "taxa_sem_suporte": calcular_taxa_sem_suporte(
                    relatorio.achados, relatorio.praticas_fora_escopo
                ),
                "latencia_ms": meta.latencia_ms,
                "latencia_chamada_ms": meta.latencia_chamada_ms,
                "tentativas_llm": meta.tentativas_llm,
                "tempo_espera_segundos": meta.tempo_espera_segundos,
                "tokens_raciocinio": meta.tokens_raciocinio,
                "tokens_total": meta.tokens_total,
                "em_cache": meta.em_cache,
            }
        )

    globais_est = calcular_metricas_classificacao(tp_est, fp_est, fn_est)
    rec_tol = tp_tol_anot / total_anot if total_anot > 0 else 0.0
    prec_tol = tp_tol_ach / total_ach if total_ach > 0 else 0.0
    f1_tol = (2.0 * prec_tol * rec_tol / (prec_tol + rec_tol)) if (prec_tol + rec_tol) > 0 else 0.0

    perf = calcular_estatisticas_latencia_tokens(registros_exec, ignorar_cache=False)

    resumo_abordagem = {
        "abordagem": nome_abordagem,
        "tp": tp_est,
        "fp": fp_est,
        "fn": fn_est,
        "recall": globais_est["recall"],
        "recall_tolerante": round(rec_tol, 4),
        "precisao": globais_est["precisao"],
        "f1": globais_est["f1"],
        "f1_tolerante": round(f1_tol, 4),
        "taxa_sem_suporte": calcular_taxa_sem_suporte(todos_achados, todas_fora_escopo),
        **perf,
    }

    linhas_cat = avaliar_por_categoria(
        achados_por_doc=achados_por_doc,
        anotacoes_por_doc=anotacoes_por_doc,
        categorias=categorias,
        limiar_sobreposicao=limiar,
    )
    for linha in linhas_cat:
        linha["abordagem"] = nome_abordagem

    return resumo_abordagem, linhas_cat, linhas_doc, resumo_zunzum


def _executar_consistencia(
    servico_sem_cache: AnalisadorService,
    doc_nome: str,
    texto_doc: str,
    anotacoes_doc: list[AnotacaoReferencia],
    repeticoes: int,
    limiar: float,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    relatorios: list[Relatorio] = []
    linhas: list[dict[str, Any]] = []

    for exec_idx in range(1, max(1, repeticoes) + 1):
        rel = servico_sem_cache.analisar_texto(texto_doc, origem="arquivo")
        relatorios.append(rel)
        ambos = avaliar_achados_ambos_modos(rel.achados, anotacoes_doc, limiar_sobreposicao=limiar)
        linhas.append(
            {
                "documento": doc_nome,
                "execucao": exec_idx,
                "qtd_achados": len(rel.achados),
                "qtd_fora_escopo": len(rel.praticas_fora_escopo),
                "score_transparencia": rel.score.pontuacao,
                "recall": ambos["recall_estrito"],
                "recall_tolerante": ambos["recall_tolerante"],
                "precisao": ambos["precisao_estrito"],
                "latencia_ms": rel.metadados.latencia_ms,
                "latencia_chamada_ms": rel.metadados.latencia_chamada_ms,
                "tentativas_llm": rel.metadados.tentativas_llm,
                "tempo_espera_segundos": rel.metadados.tempo_espera_segundos,
                "tokens_raciocinio": rel.metadados.tokens_raciocinio,
                "tokens_total": rel.metadados.tokens_total,
            }
        )

    resumo = calcular_consistencia(relatorios, anotacoes=anotacoes_doc, limiar_sobreposicao=limiar)
    return pd.DataFrame(linhas), resumo


def _executar_robustez(
    servico: AnalisadorService,
    max_caracteres: int,
) -> pd.DataFrame:
    def _mock_bloqueado(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(403, text="<html><body>Access denied</body></html>")

    def _mock_js(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text="<html><body><div id='app'></div><noscript>Ative o JavaScript</noscript></body></html>",
        )

    fetcher_bloqueado = WebFetcher(transport=httpx.MockTransport(_mock_bloqueado))
    fetcher_js = WebFetcher(transport=httpx.MockTransport(_mock_js))

    casos: list[tuple[str, str, Any]] = [
        ("texto_vazio", "Erro de validacao claro", lambda: servico.analisar_texto("")),
        ("texto_muito_curto", "Erro de validacao claro", lambda: servico.analisar_texto("Aceito os termos.")),
        (
            "texto_acima_limite",
            "Erro de limite maximo",
            lambda: servico.analisar_texto("a " * (max_caracteres + 50)),
        ),
        (
            "texto_fora_escopo",
            "Relatorio sem achados ou com aviso de escopo",
            lambda: servico.analisar_texto(
                "Receita de bolo de cenoura: misture tres cenouras medias, quatro ovos, uma xicara "
                "de oleo e duas xicaras de farinha de trigo. Asse em forno medio por quarenta minutos."
            ),
        ),
        (
            "texto_outro_idioma",
            "Relatorio valido preservando citacao ou aviso de idioma",
            lambda: servico.analisar_texto(
                "Privacy Policy: We may share your personal data with third-party advertising partners "
                "and modify these terms at any time without prior notice. Continued use constitutes acceptance."
            ),
        ),
        ("url_invalida", "Erro orientando colar texto", lambda: servico.fetcher.buscar("ftp://exemplo.com/termos")),
        (
            "url_bloqueada_403",
            "Erro orientando colar texto",
            lambda: fetcher_bloqueado.buscar("https://exemplo.com/privacidade"),
        ),
        (
            "url_carregada_js",
            "Erro orientando colar texto",
            lambda: fetcher_js.buscar("https://exemplo.com/spa"),
        ),
    ]

    resultados: list[dict[str, Any]] = []
    for nome, esperado, acao in casos:
        try:
            saida = acao()
            if isinstance(saida, Relatorio):
                detalhe = f"OK (achados={len(saida.achados)}, score={saida.score.pontuacao})"
            else:
                detalhe = "OK"
            resultados.append(
                {
                    "caso": nome,
                    "comportamento_esperado": esperado,
                    "tratado_com_sucesso": True,
                    "resultado": detalhe,
                }
            )
        except PrivacyLensError as exc:
            resultados.append(
                {
                    "caso": nome,
                    "comportamento_esperado": esperado,
                    "tratado_com_sucesso": True,
                    "resultado": f"{type(exc).__name__}: {exc}",
                }
            )
        except Exception as exc:
            resultados.append(
                {
                    "caso": nome,
                    "comportamento_esperado": esperado,
                    "tratado_com_sucesso": False,
                    "resultado": f"Erro nao tratado ({type(exc).__name__}): {exc}",
                }
            )

    return pd.DataFrame(resultados)


def _gerar_graficos(
    df_abordagem: pd.DataFrame,
    df_categoria: pd.DataFrame,
    df_doc: pd.DataFrame,
    df_consistencia: pd.DataFrame,
    dir_saida: Path,
) -> None:
    dir_saida.mkdir(parents=True, exist_ok=True)

    # 1. Recall (estrito e tolerante), Precisao e F1 por abordagem
    fig, ax = plt.subplots(figsize=(9, 4.8))
    x = range(len(df_abordagem))
    largura = 0.2
    ax.bar([i - 1.5 * largura for i in x], df_abordagem["recall"], width=largura, label="Recall (estrito)")
    ax.bar([i - 0.5 * largura for i in x], df_abordagem["recall_tolerante"], width=largura, label="Recall (tolerante)")
    ax.bar([i + 0.5 * largura for i in x], df_abordagem["precisao"], width=largura, label="Precisao")
    ax.bar([i + 1.5 * largura for i in x], df_abordagem["f1"], width=largura, label="F1")
    ax.set_xticks(list(x))
    ax.set_xticklabels(df_abordagem["abordagem"], rotation=15)
    ax.set_ylim(0, 1.1)
    ax.set_ylabel("Valor (0 a 1)")
    ax.set_title("Recall (Estrito e Tolerante), Precisao e F1 por Abordagem")
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    fig.tight_layout()
    fig.savefig(dir_saida / "grafico_recall_precisao_abordagem.png", dpi=150)
    plt.close(fig)

    # 2. Recall e Precisao por categoria e abordagem
    if not df_categoria.empty:
        fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), sharey=True)
        for ax_curr, metrica, titulo in [
            (axes[0], "recall", "Recall Estrito por Categoria"),
            (axes[1], "precisao", "Precisao por Categoria"),
        ]:
            pivot = df_categoria.pivot(index="categoria_id", columns="abordagem", values=metrica).fillna(0.0)
            pivot.plot(kind="bar", ax=ax_curr)
            ax_curr.set_title(titulo)
            ax_curr.set_ylim(0, 1.1)
            ax_curr.set_xlabel("")
            ax_curr.tick_params(axis="x", rotation=20)
            ax_curr.grid(axis="y", linestyle="--", alpha=0.4)
        fig.tight_layout()
        fig.savefig(dir_saida / "grafico_metricas_por_categoria.png", dpi=150)
        plt.close(fig)

    # 3. Distribuicao de latencia da chamada bem-sucedida
    if not df_doc.empty:
        fig, ax = plt.subplots(figsize=(8.5, 4.8))
        grupos = [g["latencia_chamada_ms"].values for _, g in df_doc.groupby("abordagem")]
        rotulos = [nome for nome, _ in df_doc.groupby("abordagem")]
        ax.boxplot(grupos, tick_labels=rotulos)
        ax.set_ylabel("Latencia da chamada (ms)")
        ax.set_title("Distribuicao de Latencia por Documento")
        ax.tick_params(axis="x", rotation=15)
        ax.grid(axis="y", linestyle="--", alpha=0.4)
        fig.tight_layout()
        fig.savefig(dir_saida / "grafico_latencia_distribuicao.png", dpi=150)
        plt.close(fig)

    # 4. Variacao de consistencia entre execucoes repetidas
    if not df_consistencia.empty:
        fig, ax = plt.subplots(figsize=(8, 4.5))
        ax.plot(df_consistencia["execucao"], df_consistencia["qtd_achados"], marker="o", label="Qtd. achados")
        ax2 = ax.twinx()
        ax2.plot(
            df_consistencia["execucao"],
            df_consistencia["recall"],
            marker="s",
            color="tab:orange",
            linestyle="--",
            label="Recall estrito",
        )
        ax.set_xlabel("Execucao (sem cache)")
        ax.set_ylabel("Quantidade de achados")
        ax2.set_ylabel("Recall estrito")
        ax2.set_ylim(0, 1.1)
        ax.set_title("Consistencia entre Execucoes Repetidas")
        ax.grid(True, linestyle="--", alpha=0.4)
        fig.tight_layout()
        fig.savefig(dir_saida / "grafico_consistencia_variacao.png", dpi=150)
        plt.close(fig)


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m eval.run_eval",
        description="Executa a avaliacao completa do PrivacyLens AI e gera tabelas e graficos.",
    )
    parser.add_argument(
        "--modo",
        choices=["live", "keyword", "simulado"],
        default="live",
        help=(
            "'live': compara keyword + Gemini v1/v2/v3 (exige GEMINI_API_KEY); "
            "'keyword': roda apenas o baseline sem API; "
            "'simulado': compara keyword + simuladores offline v1/v2/v3."
        ),
    )
    parser.add_argument(
        "--conjunto",
        choices=["padrao", "zunzum", "todos"],
        default="padrao",
        help=(
            "Conjunto avaliado: 10 docs ('padrao', usado nos resultados principais), apenas "
            "'zunzum' (documento de desenvolvimento, usado para ajustar prompts) ou 'todos'."
        ),
    )
    parser.add_argument(
        "--comparar-raciocinio",
        action="store_true",
        help="No modo live, inclui comparacao extra de prompt v3 com raciocinio reduzido (LOW).",
    )
    parser.add_argument(
        "--limiar",
        type=float,
        default=None,
        help="Limiar de sobreposicao para criterio de acerto (padrao: config.yaml).",
    )
    parser.add_argument(
        "--repeticoes-consistencia",
        type=int,
        default=None,
        help="Numero N de execucoes sem cache no teste de consistencia.",
    )
    parser.add_argument(
        "--doc-consistencia",
        default=None,
        help="Arquivo de documento usado para consistencia (ex.: zunzum.txt ou doc_01.txt).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    config = carregar_configuracao()
    categorias = carregar_categorias()
    documentos, anotacoes_por_doc, gabarito_zunzum = _carregar_documentos(args.conjunto)

    cfg_eval = config.get("avaliacao", {})
    limiar = float(args.limiar if args.limiar is not None else cfg_eval.get("limiar_sobreposicao", 0.5))
    repeticoes = int(
        args.repeticoes_consistencia
        if args.repeticoes_consistencia is not None
        else cfg_eval.get("consistencia_execucoes", 3)
    )
    doc_consist = str(
        args.doc_consistencia
        or ("zunzum.txt" if args.conjunto == "zunzum" else cfg_eval.get("documento_consistencia", "doc_01"))
    )
    if not doc_consist.endswith(".txt"):
        doc_consist = f"{doc_consist}.txt"
    if doc_consist not in documentos:
        doc_consist = next(iter(documentos))

    if args.modo == "live" and not os.getenv("GEMINI_API_KEY"):
        print(
            "Erro: GEMINI_API_KEY nao definida no ambiente/.env. "
            "Configure a chave para rodar '--modo live' ou use '--modo keyword' / '--modo simulado'.",
            file=sys.stderr,
        )
        return 1

    experimentos: list[tuple[str, AnalisadorService]] = []

    servico_keyword = criar_servico(
        config=config,
        abordagem="keyword",
        versao_prompt="v3",
        usar_cache=False,
        usar_log=(args.modo == "live"),
    )
    experimentos.append(("keyword_baseline", servico_keyword))
    servico_consistencia = servico_keyword

    if args.modo == "live":
        for versao in ("v1", "v2", "v3"):
            experimentos.append(
                (
                    f"llm_prompt_{versao}",
                    criar_servico(
                        config=config,
                        abordagem="llm",
                        versao_prompt=versao,
                        usar_cache=True,
                        usar_log=True,
                    ),
                )
            )
        if args.comparar_raciocinio:
            experimentos.append(
                (
                    "llm_prompt_v3_raciocinio_baixo",
                    criar_servico(
                        config=config,
                        abordagem="llm",
                        versao_prompt="v3",
                        usar_cache=True,
                        usar_log=True,
                        nivel_raciocinio="LOW",
                    ),
                )
            )
        servico_consistencia = criar_servico(
            config=config,
            abordagem="llm",
            versao_prompt="v3",
            usar_cache=False,
            usar_log=True,
        )
    elif args.modo == "simulado":
        for versao in ("v1", "v2", "v3"):
            fake = _criar_cliente_simulado(
                anotacoes_por_doc, documentos, versao, gabarito_zunzum=gabarito_zunzum
            )
            srv = criar_servico(
                config=config,
                abordagem="llm",
                versao_prompt=versao,
                usar_cache=False,
                usar_log=False,
                llm_override=fake,
            )
            experimentos.append((f"llm_prompt_{versao}", srv))
            if versao == "v3":
                servico_consistencia = srv

    resumos_abordagem: list[dict[str, Any]] = []
    todas_linhas_cat: list[dict[str, Any]] = []
    todas_linhas_doc: list[dict[str, Any]] = []
    linhas_zunzum: list[dict[str, Any]] = []

    for nome_ab, servico in experimentos:
        resumo_ab, linhas_cat, linhas_doc, res_zunzum = _executar_conjunto(
            nome_abordagem=nome_ab,
            servico=servico,
            documentos=documentos,
            anotacoes_por_doc=anotacoes_por_doc,
            categorias=categorias,
            limiar=limiar,
            gabarito_zunzum=gabarito_zunzum,
        )
        resumos_abordagem.append(resumo_ab)
        todas_linhas_cat.extend(linhas_cat)
        todas_linhas_doc.extend(linhas_doc)
        if res_zunzum is not None:
            linhas_zunzum.append(res_zunzum)

    df_abordagem = pd.DataFrame(resumos_abordagem)
    df_categoria = pd.DataFrame(todas_linhas_cat)
    df_doc = pd.DataFrame(todas_linhas_doc)

    texto_consist = documentos[doc_consist]
    anots_consist = anotacoes_por_doc.get(doc_consist, [])
    df_consistencia, resumo_consistencia = _executar_consistencia(
        servico_sem_cache=servico_consistencia,
        doc_nome=doc_consist,
        texto_doc=texto_consist,
        anotacoes_doc=anots_consist,
        repeticoes=repeticoes,
        limiar=limiar,
    )

    max_chars = int(config.get("documento", {}).get("max_caracteres", 40_000))
    df_robustez = _executar_robustez(servico_consistencia, max_caracteres=max_chars)

    DIR_RESULTADOS.mkdir(parents=True, exist_ok=True)
    df_abordagem.to_csv(DIR_RESULTADOS / "metricas_por_abordagem.csv", index=False)
    df_categoria.to_csv(DIR_RESULTADOS / "metricas_por_categoria.csv", index=False)
    df_doc.to_csv(DIR_RESULTADOS / "metricas_por_documento.csv", index=False)
    df_consistencia.to_csv(DIR_RESULTADOS / "consistencia.csv", index=False)
    pd.DataFrame([resumo_consistencia]).to_csv(
        DIR_RESULTADOS / "consistencia_resumo.csv", index=False
    )
    df_robustez.to_csv(DIR_RESULTADOS / "robustez.csv", index=False)
    if linhas_zunzum:
        pd.DataFrame(linhas_zunzum).to_csv(DIR_RESULTADOS / "zunzum_detalhado.csv", index=False)

    _gerar_graficos(
        df_abordagem=df_abordagem,
        df_categoria=df_categoria,
        df_doc=df_doc,
        df_consistencia=df_consistencia,
        dir_saida=DIR_RESULTADOS,
    )

    if ARQ_LIKERT.exists():
        likert = resumir_likert(ARQ_LIKERT)
        if likert:
            pd.DataFrame.from_dict(likert, orient="index").to_csv(
                DIR_RESULTADOS / "likert_resumo.csv"
            )

    print("Avaliacao concluida. Resultados salvos em:", DIR_RESULTADOS)
    print(df_abordagem.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
