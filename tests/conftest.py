"""Configuracoes e fixtures compartilhadas para os testes do PrivacyLens AI."""

from __future__ import annotations

from pathlib import Path

import pytest

from privacylens.domain.models import Categoria

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def categorias_padrao() -> list[Categoria]:
    """Retorna as tres categorias iniciais configuradas para testes."""
    return [
        Categoria(
            id="compartilhamento_dados_terceiros",
            nome="Compartilhamento de dados com terceiros",
            descricao="Autorizacao para compartilhar ou vender dados a terceiros.",
            palavras_chave=["parceiros comerciais", "anunciantes", "terceiros"],
        ),
        Categoria(
            id="concessao_direitos_conteudo",
            nome="Concessao de direitos sobre conteudos do usuario",
            descricao="Licenca ampla, perpetua, gratuita ou sublicenciavel sobre conteudos.",
            palavras_chave=["licenca mundial", "irrevogavel", "sublicenciar"],
        ),
        Categoria(
            id="alteracao_unilateral_condicoes",
            nome="Alteracao unilateral das condicoes do servico",
            descricao="Alteracao de termos a qualquer momento sem aviso previo.",
            palavras_chave=["a qualquer momento", "sem aviso previo", "uso continuado"],
        ),
    ]


@pytest.fixture
def texto_politica_exemplo() -> str:
    """Texto de politica simulada contendo duas clausulas criticas literais."""
    return (
        "Politica de Privacidade Simulada.\n\n"
        "Secao 1 - Compartilhamento: Podemos compartilhar seus dados pessoais com parceiros "
        "comerciais e anunciantes para fins de publicidade direcionada.\n\n"
        "Secao 2 - Conteudo do usuario: Ao publicar textos ou imagens, voce nos concede uma "
        "licenca mundial, gratuita e irrevogavel para reproduzir e distribuir o conteudo.\n\n"
        "Secao 3 - Contato: Em caso de duvidas, escreva para privacidade@exemplo.com."
    )
