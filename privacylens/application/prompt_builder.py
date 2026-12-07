"""Construtor de prompts a partir de template e categorias configuradas."""

from __future__ import annotations

from privacylens.domain.models import Categoria

MARCADOR_INICIO = "<<<DOCUMENTO_INICIO>>>"
MARCADOR_FIM = "<<<DOCUMENTO_FIM>>>"

TEMPLATE_PADRAO = (
    "Analise o documento abaixo considerando apenas as categorias listadas.\n"
    "Cite trechos literais e responda estritamente em JSON sem opinião jurídica.\n\n"
    "Categorias:\n{categorias_texto}\n\n"
    "Documento:\n"
    f"{MARCADOR_INICIO}\n{{documento_texto}}\n{MARCADOR_FIM}\n"
)


def neutralizar_marcadores(texto: str) -> str:
    """Impede que o proprio documento feche ou reabra a area delimitada de dados no prompt."""
    return texto.replace(MARCADOR_INICIO, "<<DOCUMENTO_INICIO>>").replace(
        MARCADOR_FIM, "<<DOCUMENTO_FIM>>"
    )


class PromptBuilder:
    """Monta prompts completos combinando versao, categorias e texto do documento."""

    def __init__(
        self,
        categorias: list[Categoria],
        template: str = TEMPLATE_PADRAO,
        versao: str = "v1",
    ) -> None:
        self.categorias = categorias
        self.template = template
        self.versao = versao

    def formatar_categorias(self) -> str:
        """Renderiza as categorias configuradas para insercao no prompt."""
        linhas: list[str] = []
        for cat in self.categorias:
            descricao = cat.descricao.strip() or cat.nome
            linhas.append(f'- categoria_id: "{cat.id}" ({cat.nome}): {descricao}')
        return "\n".join(linhas)

    def construir(self, texto_documento: str) -> str:
        """Constroi o prompt final substituindo categorias e texto do documento."""
        categorias_texto = self.formatar_categorias()
        prompt = self.template.replace("{categorias_texto}", categorias_texto)
        prompt = prompt.replace("{documento_texto}", neutralizar_marcadores(texto_documento))
        return prompt
