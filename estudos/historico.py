from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError

from .models import Diagnostico, Tentativa
from .persistencia import acrescentar_jsonl_atomico, ler_jsonl


def registrar_tentativa(diretorio_dados: str | Path, tentativa: Tentativa) -> Path:
    if tentativa.tipo_tentativa == "revisao" and not tentativa.revisao_de_tentativa_id:
        raise ValueError(
            "Tentativa de revisão precisa informar revisao_de_tentativa_id."
        )
    path = Path(diretorio_dados) / "historico" / "tentativas.jsonl"
    existing = listar_tentativas(diretorio_dados)
    if tentativa.tipo_tentativa == "primeira" and any(
        item.questao_id == tentativa.questao_id and item.tipo_tentativa == "primeira"
        for item in existing
    ):
        raise ValueError(
            f"A questão {tentativa.questao_id} já tem uma primeira tentativa; "
            "registre as tentativas seguintes como revisao."
        )
    if tentativa.tipo_tentativa == "revisao" and not any(
        item.tentativa_id == tentativa.revisao_de_tentativa_id
        for item in existing
    ):
        raise ValueError(
            "A tentativa de revisão deve referenciar uma tentativa anterior."
        )
    acrescentar_jsonl_atomico(
        path,
        tentativa.model_dump(mode="json"),
        "tentativa_id",
    )
    return path


def listar_tentativas(diretorio_dados: str | Path) -> list[Tentativa]:
    path = Path(diretorio_dados) / "historico" / "tentativas.jsonl"
    return [Tentativa.model_validate(item) for item in ler_jsonl(path)]


def importar_diagnostico(
    diretorio_dados: str | Path,
    conteudo: str,
    tentativa_id: str,
) -> Diagnostico:
    try:
        raw = json.loads(conteudo)
    except json.JSONDecodeError as error:
        raise ValueError(f"O diagnóstico precisa ser JSON válido: {error}") from error
    raw.setdefault("diagnostico_id", f"diag-{uuid4()}")
    raw.setdefault("tentativa_id", tentativa_id)
    raw.setdefault("criado_em", datetime.now().astimezone().isoformat())
    attempt = next(
        (item for item in listar_tentativas(diretorio_dados) if item.tentativa_id == tentativa_id),
        None,
    )
    if attempt is None:
        raise ValueError(f"Tentativa não encontrada: {tentativa_id}")
    if raw.get("questao_id") != attempt.questao_id:
        raise ValueError("O questao_id do diagnóstico não corresponde à tentativa informada.")
    if raw.get("tentativa_id") != attempt.tentativa_id:
        raise ValueError("O tentativa_id do diagnóstico não corresponde à tentativa informada.")
    try:
        diagnosis = Diagnostico.model_validate(raw)
    except ValidationError as error:
        raise ValueError(f"Diagnóstico fora do schema: {error}") from error

    path = Path(diretorio_dados) / "historico" / "diagnosticos.jsonl"
    acrescentar_jsonl_atomico(
        path,
        diagnosis.model_dump(mode="json"),
        "diagnostico_id",
    )
    return diagnosis


def listar_diagnosticos(diretorio_dados: str | Path) -> list[Diagnostico]:
    path = Path(diretorio_dados) / "historico" / "diagnosticos.jsonl"
    return [Diagnostico.model_validate(item) for item in ler_jsonl(path)]
