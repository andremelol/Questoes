from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class FaixaDificuldade(str, Enum):
    FACIL = "facil"
    INTERMEDIARIA = "intermediaria"
    DIFICIL = "dificil"
    MUITO_DIFICIL = "muito_dificil"


class Resultado(str, Enum):
    CORRETA = "correta"
    INCORRETA = "incorreta"
    PARCIAL = "parcial"
    NAO_AVALIADA = "nao_avaliada"


class TipoBloqueio(str, Enum):
    CONCEITO = "CONCEITO"
    INTERPRETACAO = "INTERPRETACAO"
    ESTRATEGIA = "ESTRATEGIA"
    APLICACAO = "APLICACAO"
    EXECUCAO = "EXECUCAO"
    DEMONSTRACAO = "DEMONSTRACAO"
    CONEXAO = "CONEXAO"


class TipoRevisao(str, Enum):
    ORIGINAL = "original"
    VARIANTE_DO_TOPICO = "variante_do_topico"
    INTEGRACAO_DE_CONCEITOS = "integracao_de_conceitos"


class EstadoRevisao(str, Enum):
    PENDENTE = "pendente"
    CONCLUIDA = "concluida"
    CANCELADA = "cancelada"


class Topico(Modelo):
    nivel: int = Field(ge=1, le=4)
    id: int | None = None
    nome: str = Field(min_length=1)


class Alternativa(Modelo):
    letra: str
    html: str


class Resposta(Modelo):
    valor: str | None = None
    status: str


class Questao(Modelo):
    schema_version: int = 1
    questao_id: str = Field(min_length=1)
    id_fonte: int | str
    instituicao: str
    instituicao_id: int | str | None = None
    ano: int | None = None
    fase: str | None = None
    prova_id: int | str | None = None
    numero_na_prova: int = Field(ge=0)
    tipo_fonte: int | str | None = None
    tipo: str
    dificuldade_fonte: int | str | None = None
    dificuldade_calibrada: FaixaDificuldade | None = None
    disciplina_id: int | None = None
    disciplina: str | None = None
    topicos: list[Topico] = Field(default_factory=list)
    enunciado_html: str = ""
    texto_base_html: str | None = None
    alternativas: list[Alternativa] = Field(default_factory=list)
    gabarito: Resposta
    fonte_arquivo: str
    fingerprint: str | None = None
    original: dict[str, Any] = Field(default_factory=dict, exclude=True)


class SelecaoProva(Modelo):
    quantidade_por_disciplina: dict[str, int]
    topicos: dict[str, list[str] | None] = Field(default_factory=dict)
    dificuldade: dict[str, str] = Field(default_factory=dict)
    instituicoes_pesos: dict[str, float] = Field(default_factory=dict)
    anos_por_disciplina: dict[str, list[int] | None] = Field(default_factory=dict)
    fases_por_disciplina: dict[str, list[str] | None] = Field(default_factory=dict)
    tipos_por_disciplina: dict[str, list[str] | None] = Field(default_factory=dict)
    dificuldade_fonte_map: dict[str, FaixaDificuldade] = Field(default_factory=dict)
    excluir_questoes_usadas: bool = True
    semente: int | None = None

    @model_validator(mode="after")
    def validar_quantidades_e_pesos(self) -> "SelecaoProva":
        if not self.quantidade_por_disciplina:
            raise ValueError("Informe ao menos uma disciplina e sua quantidade.")
        if any(quantidade < 1 for quantidade in self.quantidade_por_disciplina.values()):
            raise ValueError("A quantidade por disciplina deve ser maior que zero.")
        if any(peso <= 0 for peso in self.instituicoes_pesos.values()):
            raise ValueError("Os pesos das instituições devem ser maiores que zero.")
        return self


class QuestaoNaProva(Modelo):
    questao_id: str
    ordem_na_prova: int = Field(ge=1)
    id_fonte: int | str
    fonte_arquivo: str
    fingerprint: str | None = None


class ManifestoProva(Modelo):
    schema_version: int = 1
    prova_id: str
    criada_em: datetime
    status: str = "gerada"
    arquivo_html: str
    selecao: SelecaoProva
    questoes: list[QuestaoNaProva]
    total: int = Field(ge=1)
    por_disciplina: dict[str, int]


class Tentativa(Modelo):
    schema_version: int = 1
    tentativa_id: str
    questao_id: str
    prova_id: str | None = None
    revisao_de_tentativa_id: str | None = None
    realizada_em: datetime
    tipo_tentativa: Literal["primeira", "revisao"] = "primeira"
    resultado: Resultado
    dificuldade_pessoal: int = Field(ge=1, le=5)
    nivel_ajuda: int = Field(ge=0, le=5)
    tempo_segundos: int | None = Field(default=None, ge=0)
    pontuacao: float | None = Field(default=None, ge=0)


class Evidencia(Modelo):
    texto: str = Field(min_length=1)
    evidencia: str | None = None


class HipoteseBloqueio(Modelo):
    tipo: TipoBloqueio | None = None
    descricao: str = Field(min_length=1)
    evidencia: str | None = None
    confianca: float = Field(ge=0, le=1)


class ConfirmacaoBloqueio(Modelo):
    tipo: TipoBloqueio
    estado: Literal["pendente", "confirmado", "rejeitado"]


class Diagnostico(Modelo):
    schema_version: int = 1
    diagnostico_id: str
    tentativa_id: str
    questao_id: str
    criado_em: datetime
    origem: str = "chatgpt_manual"
    observacoes: list[Evidencia] = Field(default_factory=list)
    hipoteses: list[HipoteseBloqueio] = Field(default_factory=list)
    confirmacoes_estudante: list[ConfirmacaoBloqueio] = Field(default_factory=list)
    conceitos_revisar: list[str] = Field(default_factory=list)
    como_corrigi: str | None = None
    confianca_insuficiente: bool = False


class Revisao(Modelo):
    schema_version: int = 1
    revisao_id: str
    questao_id: str
    tentativa_origem_id: str
    tentativa_revisao_id: str | None = None
    criada_em: datetime
    data_prevista: date
    data_concluida: date | None = None
    tipo: TipoRevisao = TipoRevisao.VARIANTE_DO_TOPICO
    estado: EstadoRevisao = EstadoRevisao.PENDENTE


def resultado_automatico(questao: Questao, resposta: str | None) -> Resultado:
    if questao.tipo != "objetiva" or questao.gabarito.status != "disponivel":
        return Resultado.NAO_AVALIADA
    if resposta is None:
        return Resultado.NAO_AVALIADA
    correta = resposta.strip().casefold() == (questao.gabarito.valor or "").strip().casefold()
    return Resultado.CORRETA if correta else Resultado.INCORRETA
