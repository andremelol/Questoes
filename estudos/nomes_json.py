from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from .fontes import nome_instituicao_padrao, slug


def _nome_padronizado(documento: dict[str, Any]) -> str:
    instituicao = documento.get("instituicao")
    if not isinstance(instituicao, str) or not instituicao.strip():
        raise ValueError("campo 'instituicao' ausente ou inválido")

    ano = documento.get("ano")
    if isinstance(ano, bool) or not re.fullmatch(r"\d{4}", str(ano or "").strip()):
        raise ValueError("campo 'ano' ausente ou inválido")

    fase = str(documento.get("fase") or "")
    fase_explicita = re.search(r"\b(\d+)\s*(?:º|ª|°)?\s*fase\b", fase, re.IGNORECASE)
    numeros_fase = (
        [fase_explicita.group(1)]
        if fase_explicita
        else re.findall(r"\d+", fase)[:1]
    )
    if not numeros_fase:
        raise ValueError("campo 'fase' não contém número")

    instituicao_slug = slug(nome_instituicao_padrao(instituicao)).replace("-", "_")
    if not instituicao_slug:
        raise ValueError("não foi possível normalizar o campo 'instituicao'")

    return f"{instituicao_slug}_{ano}_{'_'.join(numeros_fase)}.json"


def renomear_jsons(diretorio: str | Path = "data", aplicar: bool = False) -> dict[str, Any]:
    data_dir = Path(diretorio)
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Diretório de JSONs não encontrado: {data_dir}")

    arquivos = sorted(data_dir.glob("*.json"))
    report: dict[str, Any] = {
        "arquivos_encontrados": len(arquivos),
        "renomeacoes": [],
        "renomeados": 0,
        "ignorados": 0,
        "falhas": [],
        "dry_run": not aplicar,
    }
    planejados: list[dict[str, Any]] = []
    falhas_leitura: list[dict[str, str]] = []

    for origem in arquivos:
        try:
            documento = json.loads(origem.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            falhas_leitura.append({"arquivo": origem.name, "erro": str(error)})
            continue

        if not isinstance(documento, dict) or not isinstance(documento.get("questoes"), list):
            falhas_leitura.append({
                "arquivo": origem.name,
                "erro": "JSON não é um arquivo de questões com uma lista 'questoes'",
            })
            continue

        try:
            novo_nome = _nome_padronizado(documento)
        except ValueError as error:
            report["falhas"].append({"arquivo": origem.name, "erro": str(error)})
            continue

        planejados.append({
            "origem": origem,
            "destino": data_dir / novo_nome,
            "documento": documento,
        })

    por_destino: dict[Path, list[dict[str, Any]]] = defaultdict(list)
    for item in planejados:
        por_destino[item["destino"]].append(item)

    falhas_colisao: set[Path] = set()
    for destino, grupo in por_destino.items():
        if len(grupo) < 2:
            continue
        ids_prova = [str(item["documento"].get("prova_id", "")) for item in grupo]
        ids_validos = all(re.fullmatch(r"\d+", prova_id) for prova_id in ids_prova)
        if ids_validos and len(set(ids_prova)) == len(ids_prova):
            for item, prova_id in zip(grupo, ids_prova):
                item["destino"] = destino.with_name(
                    f"{destino.stem}_{prova_id}{destino.suffix}"
                )
        else:
            for item in grupo:
                falhas_colisao.add(item["origem"])
                report["falhas"].append({
                    "arquivo": item["origem"].name,
                    "erro": f"mais de um JSON resultaria no nome {destino.name}",
                })

    destinos_finais: dict[Path, dict[str, Any]] = {}
    for item in planejados:
        origem = item["origem"]
        destino = item["destino"]
        if origem in falhas_colisao:
            continue
        if destino in destinos_finais:
            report["falhas"].append({
                "arquivo": origem.name,
                "erro": f"colisão ao gerar o nome {destino.name}",
            })
            continue
        destinos_finais[destino] = item
        if destino != origem and destino.exists():
            report["falhas"].append({
                "arquivo": origem.name,
                "erro": f"o destino {destino.name} já existe; nada foi sobrescrito",
            })
            continue
        if destino == origem:
            report["ignorados"] += 1
            continue

        rename = {"de": origem.name, "para": destino.name}
        report["renomeacoes"].append(rename)
        if aplicar:
            try:
                origem.rename(destino)
            except OSError as error:
                report["falhas"].append({
                    "arquivo": origem.name,
                    "erro": f"não foi possível renomear: {error}",
                })
                continue
            report["renomeados"] += 1

    report["falhas"].extend(falhas_leitura)
    return report
