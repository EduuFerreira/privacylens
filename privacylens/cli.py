"""Script de linha de comando para analisar um documento local com log da execucao."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app import carregar_configuracao, criar_servico
from privacylens.domain.models import PrivacyLensError, SituacaoCategoria


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m privacylens",
        description="Analisa um arquivo de termos de uso ou politica de privacidade via CLI.",
    )
    parser.add_argument("arquivo", type=Path, help="Caminho para o arquivo de texto (.txt/.md).")
    parser.add_argument(
        "--abordagem",
        choices=["llm", "keyword"],
        default="llm",
        help="Abordagem de analise: llm (padrao) ou baseline por palavras-chave.",
    )
    parser.add_argument(
        "--versao-prompt",
        default=None,
        help="Versao do prompt (ex.: v1 ou v2). Usa a configuracao ativa se omitido.",
    )
    parser.add_argument(
        "--sem-cache",
        action="store_true",
        help="Desabilita o cache em disco nesta execucao.",
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=None,
        help="Opcional: caminho para salvar o relatorio completo em JSON.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = construir_parser()
    args = parser.parse_args(argv)

    if not args.arquivo.exists():
        print(f"Erro: arquivo nao encontrado: {args.arquivo}", file=sys.stderr)
        return 1

    texto = args.arquivo.read_text(encoding="utf-8")
    config = carregar_configuracao()
    servico = criar_servico(
        config=config,
        abordagem=args.abordagem,
        versao_prompt=args.versao_prompt,
        usar_cache=not args.sem_cache,
        usar_log=True,
    )

    try:
        relatorio = servico.analisar_texto(texto, origem="arquivo")
    except PrivacyLensError as exc:
        print(f"Erro na analise: {exc}", file=sys.stderr)
        return 2

    print("=" * 60)
    print(f"PrivacyLens AI | Arquivo: {args.arquivo}")
    print(f"Score de Transparencia: {relatorio.score.pontuacao}/{relatorio.score.pontuacao_maxima}")
    print("=" * 60)
    print(f"Resumo:\n{relatorio.resumo}\n")

    print("Situacao por categoria:")
    for st_cat in relatorio.situacao_categorias:
        status_txt = (
            f"Encontrada ({st_cat.quantidade_achados})"
            if st_cat.situacao == SituacaoCategoria.ENCONTRADA
            else "Sem evidencia suficiente"
        )
        print(f"  - {st_cat.categoria_nome}: {status_txt}")

    if relatorio.achados:
        print("\nAchados:")
        for idx, achado in enumerate(relatorio.achados, start=1):
            anc = "ANCORADO" if achado.ancorado else "NAO ANCORADO"
            print(f"\n[{idx}] {achado.categoria_nome} [{anc}]")
            print(f'    Trecho: "{achado.trecho_original}"')
            print(f"    Explicacao: {achado.explicacao}")
            if achado.observacao_limitacao:
                print(f"    Observacao: {achado.observacao_limitacao}")

    if relatorio.praticas_fora_escopo:
        print("\nPraticas fora das categorias monitoradas (nao entram no score):")
        for idx, pratica in enumerate(relatorio.praticas_fora_escopo, start=1):
            anc = "ANCORADO" if pratica.ancorado else "NAO ANCORADO"
            print(f"\n[{idx}] {pratica.descricao} [{anc}]")
            print(f'    Trecho: "{pratica.trecho_original}"')

    meta = relatorio.metadados
    print("\nMetadados da execucao:")
    print(
        f"  modelo={meta.modelo} | prompt={meta.versao_prompt} | "
        f"latencia_total_ms={meta.latencia_ms:.2f} | chamada_ms={meta.latencia_chamada_ms:.2f} | "
        f"tentativas={meta.tentativas_llm} | espera_s={meta.tempo_espera_segundos:.3f} | "
        f"tokens_total={meta.tokens_total} (raciocinio={meta.tokens_raciocinio}) | cache={meta.em_cache}"
    )

    if args.saida is not None:
        args.saida.parent.mkdir(parents=True, exist_ok=True)
        args.saida.write_text(relatorio.model_dump_json(indent=2), encoding="utf-8")
        print(f"\nRelatorio JSON salvo em: {args.saida}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
