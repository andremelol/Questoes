from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def gravar_json_atomico(path: str | Path, dados: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=target.parent,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as file:
            json.dump(dados, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_name, target)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def ler_jsonl(path: str | Path) -> list[dict[str, Any]]:
    source = Path(path)
    if not source.exists():
        return []
    records = []
    with source.open(encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"JSONL inválido em {source}, linha {line_number}: {error}"
                ) from error
            if not isinstance(item, dict):
                raise ValueError(f"Registro não é um objeto em {source}, linha {line_number}.")
            records.append(item)
    return records


def acrescentar_jsonl_atomico(path: str | Path, registro: dict[str, Any], id_field: str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    records = ler_jsonl(target)
    new_id = registro.get(id_field)
    if any(item.get(id_field) == new_id for item in records):
        raise ValueError(f"Registro duplicado: {id_field}={new_id}")

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=target.parent,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as file:
            for item in records + [registro]:
                file.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_name, target)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def substituir_jsonl_atomico(path: str | Path, registros: list[dict[str, Any]]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=target.parent,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as file:
            for record in registros:
                file.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_name, target)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def obter_ids_usados(diretorio_dados: str | Path) -> set[str]:
    root = Path(diretorio_dados) / "provas_geradas"
    if not root.exists():
        return set()
    ids: set[str] = set()
    for path in root.glob("*/manifesto.json"):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"Manifesto inválido {path}: {error}") from error
        if manifest.get("status") != "gerada":
            continue
        ids.update(
            entry["questao_id"]
            for entry in manifest.get("questoes", [])
            if isinstance(entry, dict) and entry.get("questao_id")
        )
    return ids


def obter_fingerprints_usados(diretorio_dados: str | Path) -> set[str]:
    root = Path(diretorio_dados) / "provas_geradas"
    if not root.exists():
        return set()
    fingerprints: set[str] = set()
    for path in root.glob("*/manifesto.json"):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"Manifesto inválido {path}: {error}") from error
        if manifest.get("status") != "gerada":
            continue
        fingerprints.update(
            entry["fingerprint"]
            for entry in manifest.get("questoes", [])
            if isinstance(entry, dict) and entry.get("fingerprint")
        )
    return fingerprints
