"""Caso de uso principal: orquestracao da analise de documentos."""

from __future__ import annotations

import time
from typing import Any

from pydantic import ValidationError

from privacylens.application.prompt_builder import PromptBuilder
from privacylens.domain.grounding import (
    aplicar_ancoragem,
    aplicar_ancoragem_fora_escopo,
    normalizar_espacos,
)
from privacylens.domain.models import (
    Achado,
    Categoria,
    DocumentoMuitoCurtoError,
    DocumentoMuitoLongoError,
    DocumentoVazioError,
    MetadadosExecucao,
    PraticaForaEscopo,
    Relatorio,
    RespostaAnaliseLLM,
    RespostaMalformadaError,
    SituacaoCategoria,
    StatusCategoria,
)
from privacylens.domain.score import calcular_score
from privacylens.ports.fetcher import DocumentFetcher
from privacylens.ports.llm import LLMClient

CATEGORIAS_PADRAO: tuple[Categoria, ...] = (
    Categoria(
        id="compartilhamento_dados_terceiros",
        nome="Compartilhamento de dados com terceiros",
        descricao=(
            "Cláusulas que autorizam compartilhamento, divulgação ou venda de dados "
            "a terceiros, inclusive declarações que dispensam novo consentimento."
        ),
    ),
    Categoria(
        id="concessao_direitos_conteudo",
        nome="Concessão de direitos sobre conteúdos do usuário",
        descricao=(
            "Cláusulas de licença ampla, irrevogável, perpétua ou sublicenciável sobre "
            "conteúdos do usuário, inclusive se continuar valendo após exclusão ou encerramento."
        ),
    ),
    Categoria(
        id="alteracao_unilateral_condicoes",
        nome="Alteração unilateral das condições do serviço",
        descricao=(
            "Qualquer cláusula que muda, sem acordo do usuário, as regras aceitas ou o que "
            "ele recebe, incluindo modificar, suspender ou encerrar recursos pagos sem reembolso."
        ),
    ),
)

PESOS_PADRAO: dict[str, Any] = {
    "pontuacao_maxima": 100,
    "apenas_ancorados": True,
    "peso_padrao": {"penalidade_por_achado": 15, "teto_penalidade": 30},
    "categorias": {
        "compartilhamento_dados_terceiros": {"penalidade_por_achado": 15, "teto_penalidade": 35},
        "concessao_direitos_conteudo": {"penalidade_por_achado": 15, "teto_penalidade": 35},
        "alteracao_unilateral_condicoes": {"penalidade_por_achado": 15, "teto_penalidade": 30},
    },
}

_AVISOS_FIXOS: tuple[str, ...] = (
    "Resultado automatizado de caráter informativo; pode conter erros e não constitui parecer jurídico.",
    "Confira sempre os trechos destacados diretamente no documento original.",
    "Não envie dados pessoais, sensíveis ou confidenciais.",
)


class AnalisadorService:
    """Servico de aplicacao que transforma texto ou URL em um Relatorio validado."""

    def __init__(
        self,
        llm: LLMClient,
        fetcher: DocumentFetcher,
        prompt_builder: PromptBuilder | None = None,
        categorias: list[Categoria] | None = None,
        config_pesos: dict[str, Any] | None = None,
        min_caracteres: int = 50,
        max_caracteres: int = 40_000,
        max_tentativas_schema: int = 2,
        abordagem: str = "llm",
    ) -> None:
        self.llm = llm
        self.fetcher = fetcher
        self.categorias = list(categorias) if categorias is not None else list(CATEGORIAS_PADRAO)
        self.prompt_builder = prompt_builder or PromptBuilder(categorias=self.categorias)
        self.config_pesos = config_pesos if config_pesos is not None else PESOS_PADRAO
        self.min_caracteres = min_caracteres
        self.max_caracteres = max_caracteres
        self.max_tentativas_schema = max(1, max_tentativas_schema)
        self.abordagem = abordagem

        self._mapa_por_id = {c.id.lower(): c for c in self.categorias}
        self._mapa_por_nome = {normalizar_espacos(c.nome).lower(): c for c in self.categorias}

    def analisar_texto(
        self,
        texto: str,
        origem: str = "texto",
        url_origem: str | None = None,
    ) -> Relatorio:
        """Valida o texto, consulta o LLM com retry de esquema, verifica ancoragem e calcula o score."""
        self._validar_texto(texto)

        prompt_base = self.prompt_builder.construir(texto)
        inicio = time.perf_counter()
        resposta, erros_esquema, tentativas_acumuladas, espera_acumulada = (
            self._executar_com_reintentativa_schema(prompt_base)
        )
        latencia_total_ms = (time.perf_counter() - inicio) * 1000.0

        achados_mapeados, avisos_mapeamento = self._mapear_achados(resposta)
        achados_ancorados = aplicar_ancoragem(achados_mapeados, texto)
        praticas_ancoradas = aplicar_ancoragem_fora_escopo(
            self._mapear_praticas_fora_escopo(resposta), texto
        )

        situacao_categorias = self._calcular_situacao_categorias(achados_ancorados)
        score = calcular_score(achados_ancorados, self.categorias, self.config_pesos)
        avisos = self._montar_avisos(
            achados_ancorados,
            praticas_ancoradas,
            resposta.observacoes_gerais,
            avisos_mapeamento,
            erros_esquema,
        )
        metadados = self._extrair_metadados(
            latencia_fallback_ms=latencia_total_ms,
            tentativas_acumuladas=tentativas_acumuladas,
            espera_acumulada=espera_acumulada,
            origem=origem,
            url_origem=url_origem,
        )

        return Relatorio(
            resumo=resposta.resumo.strip(),
            achados=achados_ancorados,
            praticas_fora_escopo=praticas_ancoradas,
            situacao_categorias=situacao_categorias,
            score=score,
            avisos_uso=avisos,
            metadados=metadados,
        )

    def analisar_url(self, url: str) -> Relatorio:
        """Busca o texto principal de uma URL e executa o fluxo padrao de analise."""
        texto = self.fetcher.buscar(url)
        return self.analisar_texto(texto, origem="url", url_origem=url)

    def _validar_texto(self, texto: str) -> None:
        if not isinstance(texto, str) or not texto.strip():
            raise DocumentoVazioError(
                "O texto fornecido está vazio. Cole os termos de uso ou política de privacidade para analisar."
            )

        tamanho = len(texto.strip())
        if tamanho < self.min_caracteres:
            raise DocumentoMuitoCurtoError(
                f"O texto é muito curto para análise ({tamanho} caracteres; mínimo de {self.min_caracteres})."
            )

        if len(texto) > self.max_caracteres:
            raise DocumentoMuitoLongoError(
                f"O documento possui {len(texto)} caracteres e ultrapassa o limite máximo de "
                f"{self.max_caracteres} caracteres suportado nesta versão."
            )

    def _executar_com_reintentativa_schema(
        self, prompt_base: str
    ) -> tuple[RespostaAnaliseLLM, int, int, float]:
        ultimo_erro: Exception | None = None
        tentativas_acumuladas = 0
        espera_acumulada = 0.0

        for tentativa in range(1, self.max_tentativas_schema + 1):
            prompt_atual = prompt_base
            if tentativa > 1:
                prompt_atual = (
                    f"{prompt_base}\n\n"
                    "[CORREÇÃO OBRIGATÓRIA: A resposta anterior não seguiu o formato JSON esperado. "
                    "Retorne exclusivamente um JSON válido com as chaves 'resumo', 'achados', "
                    "'praticas_fora_escopo' e 'observacoes_gerais'.]"
                )
            try:
                bruto = self.llm.gerar_json(prompt_atual, RespostaAnaliseLLM)
                ultimo = getattr(self.llm, "ultima_execucao", None) or {}
                tentativas_acumuladas += int(ultimo.get("tentativas_llm", 1))
                espera_acumulada += float(ultimo.get("tempo_espera_segundos", 0.0))

                if not isinstance(bruto, dict):
                    raise RespostaMalformadaError(
                        "O provedor retornou um tipo inválido em vez de um objeto JSON."
                    )
                resposta = RespostaAnaliseLLM.model_validate(bruto)
                return resposta, tentativa - 1, tentativas_acumuladas, espera_acumulada
            except (RespostaMalformadaError, ValidationError, ValueError, TypeError) as exc:
                ultimo_erro = exc
                if isinstance(exc, RespostaMalformadaError):
                    ultimo = getattr(self.llm, "ultima_execucao", None) or {}
                    tentativas_acumuladas += int(ultimo.get("tentativas_llm", 0))
                    espera_acumulada += float(ultimo.get("tempo_espera_segundos", 0.0))

        raise RespostaMalformadaError(
            "Não foi possível obter uma resposta válida no esquema JSON esperado "
            f"após {self.max_tentativas_schema} tentativas. Detalhe: {ultimo_erro}"
        ) from ultimo_erro

    def _resolver_categoria(self, categoria_id_ou_nome: str) -> Categoria | None:
        chave = normalizar_espacos(categoria_id_ou_nome).lower()
        if chave in self._mapa_por_id:
            return self._mapa_por_id[chave]
        if chave in self._mapa_por_nome:
            return self._mapa_por_nome[chave]
        return None

    def _mapear_achados(
        self, resposta: RespostaAnaliseLLM
    ) -> tuple[list[Achado], list[str]]:
        achados: list[Achado] = []
        avisos: list[str] = []

        for item in resposta.achados:
            categoria = self._resolver_categoria(item.categoria_id)
            if categoria is None:
                avisos.append(
                    f"Achado descartado por categoria não reconhecida na configuração: '{item.categoria_id}'."
                )
                continue

            achados.append(
                Achado(
                    categoria_id=categoria.id,
                    categoria_nome=categoria.nome,
                    trecho_original=item.trecho_original,
                    explicacao=item.explicacao.strip(),
                    ancorado=False,
                    observacao_limitacao=item.observacao_limitacao,
                )
            )
        return achados, avisos

    @staticmethod
    def _mapear_praticas_fora_escopo(
        resposta: RespostaAnaliseLLM,
    ) -> list[PraticaForaEscopo]:
        return [
            PraticaForaEscopo(
                descricao=item.descricao.strip(),
                trecho_original=item.trecho_original,
                ancorado=False,
            )
            for item in resposta.praticas_fora_escopo
        ]

    def _calcular_situacao_categorias(self, achados: list[Achado]) -> list[StatusCategoria]:
        situacoes: list[StatusCategoria] = []
        for cat in self.categorias:
            achados_ancorados_cat = [
                a for a in achados if a.categoria_id == cat.id and a.ancorado
            ]
            qtd = len(achados_ancorados_cat)
            situacao = SituacaoCategoria.ENCONTRADA if qtd > 0 else SituacaoCategoria.SEM_EVIDENCIA
            situacoes.append(
                StatusCategoria(
                    categoria_id=cat.id,
                    categoria_nome=cat.nome,
                    situacao=situacao,
                    quantidade_achados=qtd,
                )
            )
        return situacoes

    def _montar_avisos(
        self,
        achados: list[Achado],
        praticas_fora_escopo: list[PraticaForaEscopo],
        observacoes_gerais: list[str],
        avisos_mapeamento: list[str],
        erros_esquema: int,
    ) -> list[str]:
        avisos = list(_AVISOS_FIXOS)

        if any(not a.ancorado for a in achados) or any(
            not p.ancorado for p in praticas_fora_escopo
        ):
            avisos.append(
                "Um ou mais trechos citados não foram localizados literalmente no documento original "
                "e aparecem sinalizados como não ancorados."
            )

        if erros_esquema > 0:
            avisos.append(
                "A primeira resposta do modelo exigiu nova tentativa por inconsistência de esquema."
            )

        for extra in [*avisos_mapeamento, *observacoes_gerais]:
            texto_extra = extra.strip()
            if texto_extra and texto_extra not in avisos:
                avisos.append(texto_extra)

        return avisos

    def _extrair_metadados(
        self,
        latencia_fallback_ms: float,
        tentativas_acumuladas: int,
        espera_acumulada: float,
        origem: str,
        url_origem: str | None,
    ) -> MetadadosExecucao:
        ultimo = getattr(self.llm, "ultima_execucao", None) or {}
        modelo = str(ultimo.get("modelo") or getattr(self.llm, "modelo", "desconhecido"))
        latencia = float(ultimo.get("latencia_ms") or latencia_fallback_ms)
        latencia_chamada = float(ultimo.get("latencia_chamada_ms") or latencia)
        tokens_entrada = int(ultimo.get("tokens_entrada") or 0)
        tokens_saida = int(ultimo.get("tokens_saida") or 0)
        tokens_raciocinio = int(ultimo.get("tokens_raciocinio") or 0)
        tokens_total = int(
            ultimo.get("tokens_total")
            or (tokens_entrada + tokens_saida + tokens_raciocinio)
        )
        em_cache = bool(ultimo.get("em_cache", False))
        tentativas_llm = max(tentativas_acumuladas, int(ultimo.get("tentativas_llm") or 0))
        tempo_espera = max(espera_acumulada, float(ultimo.get("tempo_espera_segundos") or 0.0))
        nivel_raciocinio = ultimo.get("nivel_raciocinio")

        return MetadadosExecucao(
            abordagem=self.abordagem,
            modelo=modelo,
            versao_prompt=self.prompt_builder.versao,
            latencia_ms=round(latencia, 2),
            latencia_chamada_ms=round(latencia_chamada, 2),
            tokens_entrada=tokens_entrada,
            tokens_saida=tokens_saida,
            tokens_raciocinio=tokens_raciocinio,
            tokens_total=tokens_total,
            tentativas_llm=tentativas_llm,
            tempo_espera_segundos=round(tempo_espera, 3),
            nivel_raciocinio=str(nivel_raciocinio) if nivel_raciocinio is not None else None,
            em_cache=em_cache,
            origem=origem,
            url_origem=url_origem,
        )
