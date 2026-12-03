from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .api import ClienteApiEstuda
from .config import DATA_DIR, INSTITUICOES
from .fontes import (
    NOMES_CAT,
    mesclar_metadados,
    nome_instituicao_padrao,
    parse_gabarito,
    parse_impressao,
    slug,
)
from .persistencia import gravar_json_atomico
from .reprocessamento import baixar_html_prova


def _data(payload: Any, label: str) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError(f"Resposta inválida ao consultar {label} na API Estuda.com.")
    records = payload["data"]
    if any(not isinstance(record, dict) for record in records):
        raise ValueError(f"Registro inválido ao consultar {label} na API Estuda.com.")
    return records


def listar_provas(
    cliente: ClienteApiEstuda,
    instituicao_id: int | str,
) -> list[dict[str, Any]]:
    proofs: list[dict[str, Any]] = []
    page = 1
    while True:
        response = cliente.provas(instituicao_id, page)
        proofs.extend(_data(response, "provas"))
        pagination = response.get("pagination")
        if not isinstance(pagination, dict):
            raise ValueError("Resposta da API sem informações de paginação das provas.")
        try:
            last_page = int(pagination["last_page"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("A paginação de provas retornou last_page inválido.") from error
        if last_page < page:
            raise ValueError("A paginação de provas retornou last_page inconsistente.")
        if page >= last_page:
            return proofs
        page += 1


def _caminho_arquivo(
    directory: Path,
    institution: str,
    year: int | str,
    phase: str,
    proof_id: int | str,
) -> Path:
    base = directory / f"{slug(institution)}_{year}_{slug(phase)}.json"
    if not base.exists():
        return base

    def mesmo_prova(path: Path) -> bool:
        if not path.exists():
            return False
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(
                f"Não foi possível verificar o arquivo existente {path.name}: {error}"
            ) from error
        return isinstance(existing, dict) and str(existing.get("prova_id")) == str(proof_id)

    try:
        existing = json.loads(base.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Não foi possível verificar o arquivo existente {base.name}: {error}") from error
    if isinstance(existing, dict) and str(existing.get("prova_id")) == str(proof_id):
        return base
    disambiguated = base.with_name(f"{base.stem}-{proof_id}{base.suffix}")
    if disambiguated.exists() and not mesmo_prova(disambiguated):
        raise FileExistsError(
            f"O destino {disambiguated.name} já contém outra prova; nada foi sobrescrito."
        )
    return disambiguated


def _questoes_antigas(path: Path) -> dict[int, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Não foi possível ler {path.name}: {error}") from error
    if not isinstance(document, dict) or not isinstance(document.get("questoes"), list):
        raise ValueError(f"{path.name}: formato de arquivo de prova inválido.")
    return {
        int(question["qst_id"]): question
        for question in document["questoes"]
        if isinstance(question, dict) and question.get("qst_id") is not None
    }


def baixar_provas(
    diretorio_dados: str | Path = DATA_DIR,
    *,
    instituicao: str | None = None,
    force: bool = False,
    cliente: ClienteApiEstuda | None = None,
    fetch_html: Callable[[int | str], str] = baixar_html_prova,
    intervalo: float = 0.4,
) -> dict[str, Any]:
    directory = Path(diretorio_dados)
    directory.mkdir(parents=True, exist_ok=True)
    if instituicao is not None and instituicao not in INSTITUICOES:
        raise ValueError(
            f"Vestibular desconhecido: {instituicao}. "
            f"Opções: {', '.join(INSTITUICOES)}."
        )
    owns_client = cliente is None
    api = cliente or ClienteApiEstuda()
    report: dict[str, Any] = {
        "instituicoes": 0,
        "provas_encontradas": 0,
        "baixadas": 0,
        "existentes": 0,
        "sem_questoes_permitidas": 0,
    }
    try:
        institutions = _data(api.instituicoes(), "instituições")
        ids_by_name = {
            nome_instituicao_padrao(str(item.get("sii_nome") or "")): item.get("sii_id")
            for item in institutions
            if item.get("sii_nome") and item.get("sii_id") is not None
        }
        categories = dict(NOMES_CAT)
        categories.update({
            int(item["qsc_id"]): str(item["qsc_nome"])
            for item in _data(api.categorias(), "categorias")
            if item.get("qsc_id") is not None and item.get("qsc_nome")
        })
        targets = [instituicao] if instituicao else list(INSTITUICOES)

        for name in targets:
            institution_id = ids_by_name.get(name)
            if institution_id is None:
                raise ValueError(
                    f"A API Estuda.com não retornou a instituição configurada {name}."
                )
            report["instituicoes"] += 1
            proofs = listar_provas(api, institution_id)
            report["provas_encontradas"] += len(proofs)
            proofs.sort(
                key=lambda proof: (
                    int(proof.get("spr_ano_int") or proof.get("spr_ano") or 0),
                    int(proof.get("spr_id") or 0),
                )
            )
            for proof in proofs:
                proof_id = proof.get("spr_id")
                if proof_id is None:
                    raise ValueError(f"A prova da instituição {name} veio sem spr_id.")
                year = proof.get("spr_ano_int") or proof.get("spr_ano")
                if year is None:
                    raise ValueError(f"A prova {proof_id} da instituição {name} veio sem ano.")
                phase = str(proof.get("spr_nome") or f"Prova {proof_id}")
                path = _caminho_arquivo(directory, name, year, phase, proof_id)
                if path.exists() and not force:
                    try:
                        existing = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError) as error:
                        raise ValueError(
                            f"Não foi possível ler {path.name}: {error}"
                        ) from error
                    if isinstance(existing, dict) and str(existing.get("prova_id")) == str(proof_id):
                        report["existentes"] += 1
                        continue

                old_questions = _questoes_antigas(path) if path.exists() else {}
                html = fetch_html(proof_id)
                answers = parse_gabarito(html)
                questions = parse_impressao(html, categories, answers)
                if not questions:
                    report["sem_questoes_permitidas"] += 1
                    continue
                mesclar_metadados(questions, old_questions)
                document = {
                    "instituicao": name,
                    "instituicao_id": institution_id,
                    "ano": year,
                    "fase": phase,
                    "prova_id": proof_id,
                    "total": len(questions),
                    "baixado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "questoes": questions,
                }
                gravar_json_atomico(path, document)
                report["baixadas"] += 1
                if intervalo > 0:
                    time.sleep(intervalo)
    finally:
        if owns_client:
            api.close()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Baixa provas dos vestibulares configurados para o catálogo local."
    )
    parser.add_argument("--data", default=str(DATA_DIR), help="Pasta para os JSONs.")
    parser.add_argument("--inst", choices=tuple(INSTITUICOES), help="Baixa só este vestibular.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Atualiza arquivos existentes, preservando metadados locais.",
    )
    args = parser.parse_args(argv)
    report = baixar_provas(args.data, instituicao=args.inst, force=args.force)
    print(
        f"Instituições: {report['instituicoes']}; provas encontradas: "
        f"{report['provas_encontradas']}; baixadas: {report['baixadas']}; "
        f"já existentes: {report['existentes']}; sem questões permitidas: "
        f"{report['sem_questoes_permitidas']}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
