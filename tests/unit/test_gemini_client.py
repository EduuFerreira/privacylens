"""Testes unitarios offline do GeminiClient com SDK simulado."""

from __future__ import annotations

from types import SimpleNamespace
import pytest

from privacylens.adapters.gemini_client import GeminiClient
from privacylens.domain.models import (
    ConfiguracaoLLMError,
    LimiteUsoGeminiError,
    RespostaAnaliseLLM,
    RespostaMalformadaError,
)


class _RateLimitError(Exception):
    def __init__(self, code: int = 429, msg: str = "RESOURCE_EXHAUSTED") -> None:
        super().__init__(msg)
        self.code = code


class _FakeModelsAPI:
    def __init__(self, acoes: list) -> None:
        self._acoes = acoes
        self.chamadas = 0

    def generate_content(self, model: str, contents: str, config: object):
        del model, contents, config
        acao = self._acoes[self.chamadas]
        self.chamadas += 1
        if isinstance(acao, BaseException):
            raise acao
        return acao


def test_gemini_client_extrai_parsed_e_usage_metadata() -> None:
    resposta_sdk = SimpleNamespace(
        parsed=RespostaAnaliseLLM(resumo="Resumo valido", achados=[], observacoes_gerais=[]),
        text='{"resumo": "Resumo valido", "achados": [], "observacoes_gerais": []}',
        usage_metadata=SimpleNamespace(
            prompt_token_count=100,
            candidates_token_count=40,
            thoughts_token_count=25,
            total_token_count=165,
        ),
    )
    sdk = SimpleNamespace(models=_FakeModelsAPI([resposta_sdk]))
    client = GeminiClient(
        modelo="gemini-test",
        api_key="fake-key",
        nivel_raciocinio="LOW",
        sdk_client=sdk,
    )

    dados = client.gerar_json("prompt", RespostaAnaliseLLM)
    assert dados["resumo"] == "Resumo valido"
    assert client.ultima_execucao["tokens_total"] == 165
    assert client.ultima_execucao["tokens_raciocinio"] == 25
    assert client.ultima_execucao["tentativas_llm"] == 1
    assert client.ultima_execucao["tempo_espera_segundos"] == 0.0
    assert client.ultima_execucao["nivel_raciocinio"] == "LOW"
    assert client.ultima_execucao["modelo"] == "gemini-test"


def test_gemini_client_faz_backoff_em_429_e_recupera() -> None:
    esperas: list[float] = []
    resposta_ok = SimpleNamespace(
        parsed=None,
        text='{"resumo": "Recuperado", "achados": [], "observacoes_gerais": []}',
        usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=5, total_token_count=15),
    )
    sdk = SimpleNamespace(models=_FakeModelsAPI([_RateLimitError(429), _RateLimitError(429), resposta_ok]))
    client = GeminiClient(
        api_key="fake-key",
        max_tentativas_rate_limit=4,
        espera_inicial_segundos=1.5,
        fator_backoff=2.0,
        sdk_client=sdk,
        sleep_fn=esperas.append,
    )

    dados = client.gerar_json("prompt", RespostaAnaliseLLM)
    assert dados["resumo"] == "Recuperado"
    assert esperas == [1.5, 3.0]
    assert client.ultima_execucao["tentativas_llm"] == 3
    assert client.ultima_execucao["tempo_espera_segundos"] == 4.5
    assert client.ultima_execucao["latencia_chamada_ms"] >= 0.0


def test_gemini_client_dispara_erro_quando_cota_esgota() -> None:
    sdk = SimpleNamespace(models=_FakeModelsAPI([_RateLimitError(429), _RateLimitError(429)]))
    client = GeminiClient(
        api_key="fake-key",
        max_tentativas_rate_limit=2,
        sdk_client=sdk,
        sleep_fn=lambda _: None,
    )

    with pytest.raises(LimiteUsoGeminiError):
        client.gerar_json("prompt", RespostaAnaliseLLM)


def test_gemini_client_exige_api_key_e_detecta_json_invalido(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    sem_chave = GeminiClient(api_key=None)
    with pytest.raises(ConfiguracaoLLMError):
        sem_chave.gerar_json("prompt", RespostaAnaliseLLM)

    sdk_invalido = SimpleNamespace(
        models=_FakeModelsAPI([SimpleNamespace(parsed=None, text="nao e json", usage_metadata=None)])
    )
    client_invalido = GeminiClient(api_key="fake-key", sdk_client=sdk_invalido)
    with pytest.raises(RespostaMalformadaError):
        client_invalido.gerar_json("prompt", RespostaAnaliseLLM)


def test_gemini_client_json_truncado_com_numero_429_nao_vira_erro_de_cota() -> None:
    """A mensagem do JSONDecodeError traz 'column 429'; isso nao e rate limit e nao deve gerar backoff."""
    esperas: list[float] = []
    texto_invalido = '{"resumo": "' + "x" * 414 + '" "y"}'
    modelos_api = _FakeModelsAPI(
        [SimpleNamespace(parsed=None, text=texto_invalido, usage_metadata=None)]
    )
    sdk = SimpleNamespace(models=modelos_api)
    client = GeminiClient(
        api_key="fake-key",
        max_tentativas_rate_limit=4,
        sdk_client=sdk,
        sleep_fn=esperas.append,
    )

    with pytest.raises(RespostaMalformadaError) as info:
        client.gerar_json("prompt", RespostaAnaliseLLM)

    assert "429" in str(info.value)  # a mensagem realmente contem o numero
    assert esperas == []  # sem espera/backoff
    assert modelos_api.chamadas == 1  # sem nova tentativa


def test_gemini_client_classifica_erros_transitorios_por_codigo_ou_texto() -> None:
    eh_transitorio = GeminiClient._eh_erro_limite_ou_transitorio

    assert eh_transitorio(_RateLimitError(429))
    assert eh_transitorio(_RateLimitError(503, "Service Unavailable"))
    assert eh_transitorio(RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded"))
    assert eh_transitorio(RuntimeError("Too many requests"))
    assert not eh_transitorio(RuntimeError("falha na linha 1429 do arquivo"))
    assert not eh_transitorio(RuntimeError("API key not valid"))
    assert not eh_transitorio(RespostaMalformadaError("JSON invalido: column 429"))
