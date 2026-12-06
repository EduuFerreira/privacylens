"""Views Streamlit do PrivacyLens AI."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable

import streamlit as st

from privacylens.domain.models import Achado, Relatorio, SituacaoCategoria


def configurar_pagina() -> None:
    """Configura título e layout da página Streamlit."""
    st.set_page_config(
        page_title="PrivacyLens AI",
        page_icon="🔍",
        layout="wide",
    )


def renderizar_cabecalho_e_avisos() -> None:
    """Renderiza cabeçalho e avisos fixos obrigatórios de uso e privacidade."""
    st.title("PrivacyLens AI")
    st.caption(
        "Resumo acessível e destaque de cláusulas de risco em termos de uso e políticas de privacidade."
    )

    st.warning(
        "**Avisos importantes antes de usar:**\n"
        "- **Resultado automatizado:** esta análise é informativa, pode conter erros ou omissões e **não constitui parecer jurídico**.\n"
        "- **Conferência obrigatória:** confira sempre os trechos citados diretamente no documento original.\n"
        "- **Privacidade (API gratuita do Gemini):** não envie dados pessoais, sensíveis ou confidenciais. "
        "Utilize apenas documentos públicos ou simulados."
    )


def renderizar_entrada(
    max_caracteres: int,
    on_analisar_texto: Callable[[str], None],
    on_analisar_url: Callable[[str], None],
    sugerir_aba_texto: bool,
    erro_atual: str | None,
) -> None:
    """Renderiza as abas de entrada por texto colado e URL."""
    aba_texto, aba_url = st.tabs(["Colar texto", "Analisar por URL"])

    with aba_texto:
        st.markdown(
            f"Cole abaixo o texto integral ou trecho relevante do documento "
            f"(limite atual: **{max_caracteres:,} caracteres**)."
        )
        texto = st.text_area(
            "Texto dos termos de uso ou política de privacidade",
            key="texto_input",
            height=260,
            placeholder="Cole aqui o texto público ou simulado (não cole dados pessoais)...",
        )
        st.caption(f"Caracteres informados: {len(texto)} / {max_caracteres}")
        if st.button("Analisar texto", type="primary", key="btn_analisar_texto"):
            on_analisar_texto(texto)

    with aba_url:
        st.markdown(
            "Informe o endereço **http://** ou **https://** de uma página pública. "
            "Páginas carregadas por JavaScript ou bloqueadas podem exigir copiar e colar o texto."
        )
        url = st.text_input(
            "URL do documento",
            key="url_input",
            placeholder="https://exemplo.com/politica-de-privacidade",
        )
        if st.button("Buscar e analisar URL", type="primary", key="btn_analisar_url"):
            on_analisar_url(url)

    if erro_atual:
        st.error(erro_atual)
        if sugerir_aba_texto:
            st.info(
                "Sugestão: abra a página no seu navegador, copie o texto dos termos ou política e "
                "cole na aba **Colar texto**."
            )


def renderizar_relatorio(relatorio: Relatorio) -> None:
    """Renderiza o relatório completo com score, categorias, achados, metadados e download JSON."""
    st.divider()
    st.header("Resultado da análise")

    ancorados = sum(1 for a in relatorio.achados if a.ancorado)
    cats_encontradas = sum(
        1 for s in relatorio.situacao_categorias if s.situacao == SituacaoCategoria.ENCONTRADA
    )

    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric(
            "Score de Transparência (exploratório)",
            f"{relatorio.score.pontuacao} / {relatorio.score.pontuacao_maxima}",
        )
        st.progress(relatorio.score.pontuacao / max(1, relatorio.score.pontuacao_maxima))
    with col2:
        st.metric("Achados listados", str(len(relatorio.achados)))
        st.caption(f"Ancorados literalmente no original: {ancorados} de {len(relatorio.achados)}")
    with col3:
        st.metric(
            "Categorias com evidência",
            f"{cats_encontradas} de {len(relatorio.situacao_categorias)}",
        )

    st.caption(relatorio.score.aviso)

    st.subheader("Resumo em linguagem acessível")
    st.write(relatorio.resumo)

    st.subheader("Análise por categoria")
    achados_por_cat: dict[str, list[Achado]] = defaultdict(list)
    for achado in relatorio.achados:
        achados_por_cat[achado.categoria_id].append(achado)

    for status in relatorio.situacao_categorias:
        achados_cat = achados_por_cat.get(status.categoria_id, [])
        if status.situacao == SituacaoCategoria.ENCONTRADA:
            rotulo = f"✅ {status.categoria_nome} — Encontrada ({status.quantidade_achados} ancorado(s))"
            expandido = True
        else:
            rotulo = f"ℹ️ {status.categoria_nome} — Sem evidência suficiente"
            expandido = bool(achados_cat)

        with st.expander(rotulo, expanded=expandido):
            if not achados_cat:
                st.write(
                    "Não foram encontradas evidências suficientes desta categoria no texto analisado."
                )
            else:
                for idx, achado in enumerate(achados_cat, start=1):
                    st.markdown(f"**Achado {idx} — Trecho original citado:**")
                    st.code(achado.trecho_original, language=None)
                    st.markdown(f"**Explicação simples:** {achado.explicacao}")
                    if achado.ancorado:
                        st.success("Ancorado: trecho localizado literalmente no documento original.")
                    else:
                        st.warning(
                            "Não ancorado: este trecho não foi localizado literalmente no texto original."
                        )
                    if achado.observacao_limitacao:
                        st.caption(f"Limitação / observação: {achado.observacao_limitacao}")
                    if idx < len(achados_cat):
                        st.divider()

    with st.expander("Outras práticas relevantes fora das categorias monitoradas", expanded=bool(relatorio.praticas_fora_escopo)):
        st.caption(
            "Estas práticas não fazem parte das três categorias principais e não alteram o Score de Transparência."
        )
        if not relatorio.praticas_fora_escopo:
            st.write("Nenhuma prática adicional fora das categorias foi destacada.")
        else:
            for idx, pratica in enumerate(relatorio.praticas_fora_escopo, start=1):
                st.markdown(f"**Prática {idx}:** {pratica.descricao}")
                st.code(pratica.trecho_original, language=None)
                if pratica.ancorado:
                    st.success("Ancorado: trecho localizado literalmente no documento original.")
                else:
                    st.warning(
                        "Não ancorado: este trecho não foi localizado literalmente no texto original."
                    )
                if pratica.observacao_limitacao:
                    st.caption(f"Limitação / observação: {pratica.observacao_limitacao}")
                if idx < len(relatorio.praticas_fora_escopo):
                    st.divider()

    with st.expander("Detalhamento do Score de Transparência"):
        for detalhe in relatorio.score.detalhes_por_categoria:
            st.write(
                f"- **{detalhe.categoria_nome}**: {detalhe.quantidade_achados_considerados} "
                f"achado(s) considerado(s) | penalidade aplicada: -{detalhe.penalidade_aplicada:.1f} "
                f"(teto: {detalhe.teto_penalidade:.1f})"
            )

    with st.expander("Avisos de uso e metadados da execução"):
        st.markdown("**Avisos:**")
        for aviso in relatorio.avisos_uso:
            st.write(f"- {aviso}")

        meta = relatorio.metadados
        st.markdown("**Metadados técnicos:**")
        st.json(meta.model_dump())

    st.download_button(
        label="Baixar relatório em JSON",
        data=relatorio.model_dump_json(indent=2),
        file_name="relatorio_privacylens.json",
        mime="application/json",
    )
