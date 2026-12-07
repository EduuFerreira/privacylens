"""Testes unitarios offline do CachedClient (cache em disco)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from privacylens.adapters.cached_client import CachedClient
from privacylens.adapters.fake_client import FakeClient
from privacylens.domain.models import RespostaAnaliseLLM

RESPOSTA = {
    "resumo": "Resumo de teste",
    "achados": [],
    "praticas_fora_escopo": [],
    "observacoes_gerais": [],
}


def _cliente(fake: FakeClient, pasta: Path, **extra: object) -> CachedClient:
    return CachedClient(fake, cache_dir=pasta, modelo="m", versao_prompt="v1", **extra)


def test_cached_client_segunda_chamada_vem_do_cache(tmp_path: Path) -> None:
    fake = FakeClient(RESPOSTA)
    cliente = _cliente(fake, tmp_path)

    primeira = cliente.gerar_json("prompt", RespostaAnaliseLLM)
    assert cliente.ultima_execucao["em_cache"] is False

    segunda = cliente.gerar_json("prompt", RespostaAnaliseLLM)
    assert segunda == primeira
    assert len(fake.chamadas) == 1
    assert cliente.ultima_execucao["em_cache"] is True
    assert cliente.ultima_execucao["tokens_total"] == 0
    assert cliente.ultima_execucao["tentativas_llm"] == 0


@pytest.mark.parametrize(
    "conteudo_invalido",
    [
        "{conteudo quebrado",  # JSON invalido
        "[]",  # JSON valido, mas nao e objeto
        '{"modelo": "m"}',  # sem o campo "resultado"
        '{"resultado": "texto"}',  # "resultado" nao e objeto
    ],
)
def test_cached_client_arquivo_invalido_conta_como_falha_de_cache(
    tmp_path: Path, conteudo_invalido: str
) -> None:
    fake = FakeClient(RESPOSTA)
    cliente = _cliente(fake, tmp_path)
    cliente.gerar_json("prompt", RespostaAnaliseLLM)
    (arquivo,) = tmp_path.glob("*.json")
    arquivo.write_text(conteudo_invalido, encoding="utf-8")

    resultado = cliente.gerar_json("prompt", RespostaAnaliseLLM)

    assert resultado == RESPOSTA
    assert len(fake.chamadas) == 2  # consultou o cliente interno de novo
    assert json.loads(arquivo.read_text(encoding="utf-8"))["resultado"] == RESPOSTA  # reescreveu


def test_cached_client_chave_considera_temperatura_e_demais_parametros(tmp_path: Path) -> None:
    fake = FakeClient(RESPOSTA)
    baixa = _cliente(fake, tmp_path, extra_chave={"temperatura": 0.1})
    alta = _cliente(fake, tmp_path, extra_chave={"temperatura": 0.7})

    baixa.gerar_json("prompt", RespostaAnaliseLLM)
    alta.gerar_json("prompt", RespostaAnaliseLLM)

    assert len(fake.chamadas) == 2
    assert len(list(tmp_path.glob("*.json"))) == 2


def test_cached_client_nao_grava_resposta_fora_do_esquema(tmp_path: Path) -> None:
    fake = FakeClient({"resumo": "sem as demais chaves obrigatorias do esquema", "achados": [{}]})
    cliente = _cliente(fake, tmp_path)

    cliente.gerar_json("prompt", RespostaAnaliseLLM)

    assert list(tmp_path.glob("*.json")) == []
