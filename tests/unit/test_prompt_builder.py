"""Testes unitarios do PromptBuilder."""

from __future__ import annotations

from privacylens.application.prompt_builder import MARCADOR_FIM, MARCADOR_INICIO, PromptBuilder
from privacylens.domain.models import Categoria


def test_prompt_builder_inclui_todas_categorias_e_preserva_chaves_no_documento(
    categorias_padrao: list[Categoria],
) -> None:
    categorias = [
        *categorias_padrao,
        Categoria(
            id="nova_categoria_config",
            nome="Retencao indefinida de dados",
            descricao="Guarda de dados por prazo indeterminado.",
        ),
    ]
    builder = PromptBuilder(categorias=categorias, versao="v2")
    doc = "Texto com {chaves} literais no meio do contrato."

    prompt = builder.construir(doc)
    assert builder.versao == "v2"
    assert "nova_categoria_config" in prompt
    assert "compartilhamento_dados_terceiros" in prompt
    assert MARCADOR_INICIO in prompt
    assert MARCADOR_FIM in prompt
    assert doc in prompt
