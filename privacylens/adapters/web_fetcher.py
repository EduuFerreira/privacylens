"""Adaptador HTTP para captura e extracao do texto principal de URLs."""

from __future__ import annotations

from urllib.parse import urlparse

import httpx
import trafilatura

from privacylens.domain.models import (
    ErroCapturaURLError,
    ExtracaoInsuficienteError,
    URLInvalidaError,
)

_MSG_ORIENTACAO_COLAR = (
    "Copie o texto diretamente do site e utilize a aba 'Colar texto' para concluir a análise."
)


class WebFetcher:
    """Busca paginas http/https com limite de tempo e tamanho e extrai o conteudo principal."""

    def __init__(
        self,
        timeout_segundos: float = 15.0,
        max_bytes: int = 2_097_152,
        min_caracteres: int = 200,
        user_agent: str = "PrivacyLensAI/0.1 (Projeto Academico IFSP Pirituba)",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.timeout_segundos = timeout_segundos
        self.max_bytes = max_bytes
        self.min_caracteres = min_caracteres
        self.user_agent = user_agent
        self._transport = transport

    def buscar(self, url: str) -> str:
        """Valida a URL, baixa o HTML com limites e extrai o texto principal."""
        self._validar_url(url)

        try:
            with httpx.Client(
                timeout=self.timeout_segundos,
                follow_redirects=True,
                transport=self._transport,
                headers={"User-Agent": self.user_agent},
            ) as client:
                with client.stream("GET", url.strip()) as resposta:
                    self._validar_url(str(resposta.url))
                    self._validar_status_http(resposta.status_code)
                    self._validar_content_length(resposta.headers.get("content-length"))
                    content_type = (resposta.headers.get("content-type") or "").lower()
                    self._validar_content_type(content_type)

                    conteudo_bytes = self._ler_com_limite(resposta)
                    encoding = resposta.encoding or "utf-8"
                    texto_bruto = conteudo_bytes.decode(encoding, errors="replace")
        except ErroCapturaURLError:
            raise
        except httpx.TimeoutException as exc:
            raise ErroCapturaURLError(
                f"Tempo limite excedido ao acessar a URL ({self.timeout_segundos}s). {_MSG_ORIENTACAO_COLAR}"
            ) from exc
        except httpx.HTTPError as exc:
            raise ErroCapturaURLError(
                f"Não foi possível acessar a URL informada ({exc}). {_MSG_ORIENTACAO_COLAR}"
            ) from exc

        return self._extrair_texto_principal(texto_bruto, content_type)

    @staticmethod
    def _validar_url(url: str) -> None:
        if not isinstance(url, str) or not url.strip():
            raise URLInvalidaError(f"A URL informada está vazia. {_MSG_ORIENTACAO_COLAR}")

        parsed = urlparse(url.strip())
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            raise URLInvalidaError(
                "URL inválida: informe um endereço completo começando com http:// ou https://. "
                f"{_MSG_ORIENTACAO_COLAR}"
            )

    @staticmethod
    def _validar_status_http(status_code: int) -> None:
        if status_code in (401, 403, 429):
            raise ExtracaoInsuficienteError(
                f"O site bloqueou o acesso automatizado (HTTP {status_code}). {_MSG_ORIENTACAO_COLAR}"
            )
        if status_code >= 400:
            raise ErroCapturaURLError(
                f"A página retornou erro HTTP {status_code}. {_MSG_ORIENTACAO_COLAR}"
            )

    def _validar_content_length(self, content_length: str | None) -> None:
        if not content_length:
            return
        try:
            tamanho = int(content_length)
        except ValueError:
            return
        if tamanho > self.max_bytes:
            raise ErroCapturaURLError(
                f"A página ultrapassa o limite máximo de download ({self.max_bytes} bytes). "
                f"{_MSG_ORIENTACAO_COLAR}"
            )

    @staticmethod
    def _validar_content_type(content_type: str) -> None:
        if not content_type:
            return
        aceitos = ("text/html", "application/xhtml+xml", "text/plain")
        if not any(tipo in content_type for tipo in aceitos):
            raise ErroCapturaURLError(
                f"Tipo de conteúdo não suportado para leitura automática ({content_type}). "
                f"{_MSG_ORIENTACAO_COLAR}"
            )

    def _ler_com_limite(self, resposta: httpx.Response) -> bytes:
        acumulado = bytearray()
        for chunk in resposta.iter_bytes():
            acumulado.extend(chunk)
            if len(acumulado) > self.max_bytes:
                raise ErroCapturaURLError(
                    f"O conteúdo baixado excedeu o limite de {self.max_bytes} bytes. "
                    f"{_MSG_ORIENTACAO_COLAR}"
                )
        return bytes(acumulado)

    def _extrair_texto_principal(self, texto_bruto: str, content_type: str) -> str:
        if "text/plain" in content_type:
            extraido = texto_bruto.strip()
        else:
            extraido = trafilatura.extract(
                texto_bruto,
                include_comments=False,
                include_tables=True,
            )
            extraido = (extraido or "").strip()

        if len(extraido) < self.min_caracteres:
            raise ExtracaoInsuficienteError(
                "Não foi possível extrair texto suficiente da página (ela pode depender de JavaScript, "
                "exigir autenticação ou estar bloqueada para coleta). "
                f"{_MSG_ORIENTACAO_COLAR}"
            )
        return extraido
