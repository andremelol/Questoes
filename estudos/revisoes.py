from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from .models import (
    EstadoRevisao,
    Resultado,
    Revisao,
    Tentativa,
    TipoRevisao,
)
from .persistencia import (
    acrescentar_jsonl_atomico,
    ler_jsonl,
    substituir_jsonl_atomico,
)


def intervalo_revisao(tentativa: Tentativa) -> int | None:
    if tentativa.resultado == Resultado.NAO_AVALIADA:
        return None
    if (
        tentativa.resultado in {Resultado.INCORRETA, Resultado.PARCIAL}
        or tentativa.dificuldade_pessoal == 5
        or tentativa.nivel_ajuda >= 4
    ):
        return 1
    if tentativa.dificuldade_pessoal == 4 or tentativa.nivel_ajuda in {2, 3}:
        return 3
    if tentativa.dificuldade_pessoal == 3 or tentativa.nivel_ajuda == 1:
        return 7
    if tentativa.nivel_ajuda == 0:
        if tentativa.tipo_tentativa == "revisao" and tentativa.resultado == Resultado.CORRETA:
            return 30
        return 14
    return 7


def agendar_revisao(
    diretorio_dados: str | Path,
    tentativa: Tentativa,
    tipo: TipoRevisao = TipoRevisao.VARIANTE_DO_TOPICO,
) -> Revisao | None:
    days = intervalo_revisao(tentativa)
    if days is None:
        return None
    created = datetime.now().astimezone()
    review = Revisao(
        revisao_id=f"rev-{uuid4()}",
        questao_id=tentativa.questao_id,
        tentativa_origem_id=tentativa.tentativa_id,
        criada_em=created,
        data_prevista=(created.date() + timedelta(days=days)),
        tipo=tipo,
        estado=EstadoRevisao.PENDENTE,
    )
    path = Path(diretorio_dados) / "historico" / "revisoes.jsonl"
    acrescentar_jsonl_atomico(path, review.model_dump(mode="json"), "revisao_id")
    return review


def listar_revisoes(diretorio_dados: str | Path) -> list[Revisao]:
    path = Path(diretorio_dados) / "historico" / "revisoes.jsonl"
    return [Revisao.model_validate(item) for item in ler_jsonl(path)]


def concluir_revisao(
    diretorio_dados: str | Path,
    revisao_id: str,
    tentativa: Tentativa,
) -> Revisao:
    path = Path(diretorio_dados) / "historico" / "revisoes.jsonl"
    records = ler_jsonl(path)
    for index, record in enumerate(records):
        if record.get("revisao_id") != revisao_id:
            continue
        review = Revisao.model_validate(record)
        if review.estado != EstadoRevisao.PENDENTE:
            raise ValueError(f"A revisão {revisao_id} não está pendente.")
        if tentativa.tipo_tentativa != "revisao":
            raise ValueError("A tentativa vinculada precisa ter tipo_tentativa='revisao'.")
        if tentativa.revisao_de_tentativa_id != review.tentativa_origem_id:
            raise ValueError("A tentativa não referencia a tentativa que originou a revisão.")
        record["tentativa_revisao_id"] = tentativa.tentativa_id
        record["data_concluida"] = date.today().isoformat()
        record["estado"] = EstadoRevisao.CONCLUIDA.value
        records[index] = record
        substituir_jsonl_atomico(path, records)
        return Revisao.model_validate(record)
    raise KeyError(f"Revisão não encontrada: {revisao_id}")


def revisoes_pendentes(diretorio_dados: str | Path, em: date | None = None) -> list[Revisao]:
    today = em or date.today()
    return [
        review
        for review in listar_revisoes(diretorio_dados)
        if review.estado == EstadoRevisao.PENDENTE and review.data_prevista <= today
    ]
