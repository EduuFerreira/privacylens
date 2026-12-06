"""Modelos de dominio e excecoes do PrivacyLens AI (camada pura, sem I/O)."""

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, Field


class PrivacyLensError(Exception):
    """Excecao base da aplicacao."""


class DocumentoInvalidoError(PrivacyLensError):
    """Erro de validacao do texto de entrada."""


class DocumentoVazioError(DocumentoInvalidoError):
    """O documento enviado esta vazio ou contem apenas espacos."""


class DocumentoMuitoCurtoError(DocumentoInvalidoError):
    """O documento nao atinge o tamanho minimo para analise."""


class DocumentoMuitoLongoError(DocumentoInvalidoError):
    """O documento ultrapassa o limite maximo de caracteres suportado."""


class ErroCapturaURLError(PrivacyLensError):
    """Erro ao capturar ou extrair conteudo de uma URL."""

    def __init__(self, mensagem: str, sugerir_colar_texto: bool = True) -> None:
        super().__init__(mensagem)
        self.sugerir_colar_texto = sugerir_colar_texto


class URLInvalidaError(ErroCapturaURLError):
    """A URL informada nao usa http/https ou e malformada."""


class ExtracaoInsuficienteError(ErroCapturaURLError):
    """A pagina retornou conteudo vazio ou insuficiente (ex.: bloqueio ou JS)."""


class ErroLLMError(PrivacyLensError):
    """Erro na comunicacao ou resposta do provedor de linguagem."""


class ConfiguracaoLLMError(ErroLLMError):
    """Configuracao ausente ou invalida para o cliente LLM (ex.: API key)."""


class RespostaMalformadaError(ErroLLMError):
    """A resposta do LLM nao e um JSON valido ou nao segue o esquema esperado."""


class LimiteUsoGeminiError(ErroLLMError):
    """Limite de requisicoes/cota da API do Gemini atingido apos novas tentativas."""


class SituacaoCategoria(str, Enum):
    """Situacao agregada de uma categoria monitorada no relatorio."""

    ENCONTRADA = "encontrada"
    SEM_EVIDENCIA = "sem_evidencia_suficiente"


class Categoria(BaseModel):
    """Definicao de uma categoria de risco carregada da configuracao."""

    id: str = Field(..., min_length=1)
    nome: str = Field(..., min_length=1)
    descricao: str = ""
    palavras_chave: list[str] = Field(default_factory=list)


class AchadoLLM(BaseModel):
    """Estrutura de achado retornada diretamente no JSON do LLM."""

    categoria_id: str = Field(..., min_length=1)
    trecho_original: str = Field(..., min_length=1)
    explicacao: str = Field(..., min_length=1)
    observacao_limitacao: str | None = None


class PraticaForaEscopoLLM(BaseModel):
    """Prática relevante fora das categorias monitoradas retornada pelo LLM."""

    descricao: str = Field(..., min_length=1)
    trecho_original: str = Field(..., min_length=1)


class RespostaAnaliseLLM(BaseModel):
    """Esquema JSON estruturado esperado como saida do LLM."""

    resumo: str = Field(..., min_length=1)
    achados: list[AchadoLLM] = Field(default_factory=list)
    praticas_fora_escopo: list[PraticaForaEscopoLLM] = Field(default_factory=list)
    observacoes_gerais: list[str] = Field(default_factory=list)


class Achado(BaseModel):
    """Achado validado e verificado quanto a ancoragem no documento original."""

    categoria_id: str
    categoria_nome: str
    trecho_original: str
    explicacao: str
    ancorado: bool = False
    observacao_limitacao: str | None = None


class PraticaForaEscopo(BaseModel):
    """Prática relevante fora das três categorias verificada quanto à ancoragem literal."""

    descricao: str
    trecho_original: str
    ancorado: bool = False
    observacao_limitacao: str | None = None


class StatusCategoria(BaseModel):
    """Resumo da situacao de cada categoria configurada."""

    categoria_id: str
    categoria_nome: str
    situacao: SituacaoCategoria
    quantidade_achados: int = 0


class PenalidadeCategoria(BaseModel):
    """Detalhamento da penalidade aplicada a uma categoria no Score."""

    categoria_id: str
    categoria_nome: str
    quantidade_achados_considerados: int = 0
    penalidade_aplicada: float = 0.0
    teto_penalidade: float = 0.0


class ScoreTransparencia(BaseModel):
    """Score exploratorio de transparencia (0 a 100)."""

    pontuacao: int = Field(..., ge=0, le=100)
    pontuacao_maxima: int = 100
    detalhes_por_categoria: list[PenalidadeCategoria] = Field(default_factory=list)
    aviso: str = (
        "Score exploratório baseado apenas nas categorias analisadas; "
        "não equivale a certificação de segurança ou conformidade legal."
    )


class MetadadosExecucao(BaseModel):
    """Metadados técnicos e de desempenho da execução (sem custo financeiro)."""

    abordagem: str = "llm"
    modelo: str = "desconhecido"
    versao_prompt: str = "v1"
    latencia_ms: float = 0.0
    latencia_chamada_ms: float = 0.0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    tokens_raciocinio: int = 0
    tokens_total: int = 0
    tentativas_llm: int = 1
    tempo_espera_segundos: float = 0.0
    nivel_raciocinio: str | None = None
    em_cache: bool = False
    origem: str = "texto"
    url_origem: str | None = None


class Relatorio(BaseModel):
    """Relatório final produzido pelo AnalisadorService."""

    resumo: str
    achados: list[Achado] = Field(default_factory=list)
    praticas_fora_escopo: list[PraticaForaEscopo] = Field(default_factory=list)
    situacao_categorias: list[StatusCategoria] = Field(default_factory=list)
    score: ScoreTransparencia
    avisos_uso: list[str] = Field(default_factory=list)
    metadados: MetadadosExecucao
