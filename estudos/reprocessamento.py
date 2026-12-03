from __future__ import annotations

import argparse
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import requests

from .fontes import (
    APP,
    NOMES_CAT,
    mesclar_metadados,
    nome_instituicao_padrao,
    parse_gabarito,
    parse_impressao,
)
from .persistencia import gravar_json_atomico

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def baixar_html_prova(
    prova_id: int | str,
    sessao: requests.Session | None = None,
    max_tentativas: int = 5,
) -> str:
    client = sessao or requests.Session()
    owns_session = sessao is None
    url = f"{APP}/questoes_imprimir/"
    headers = {
        "accept": "*/*",
        "accept-language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        "user-agent": USER_AGENT,
    }
    try:
        for attempt in range(max_tentativas):
            response = client.get(
                url,
                headers=headers,
                params={"prova": prova_id, "gabarito": 1},
                timeout=(10, 120),
            )
            if response.status_code in _RETRYABLE_STATUS:
                retry_after = response.headers.get("retry-after")
                try:
                    delay = min(120, max(1, int(retry_after))) if retry_after else min(
                        60, 2**attempt
                    )
                except ValueError:
                    delay = min(60, 2**attempt)
                response.close()
                if attempt + 1 == max_tentativas:
                    response.raise_for_status()
                time.sleep(delay)
                continue

            response.raise_for_status()
            if not response.content:
                raise ValueError(f"A página da prova {prova_id} retornou conteúdo vazio.")
            return response.content.decode("iso-8859-1", errors="replace")
        raise RuntimeError(f"Não foi possível baixar a prova {prova_id}.")
    finally:
        if owns_session:
            client.close()


def _reprocessar_documento(
    path: Path,
    fetch_html: Callable[[int | str], str],
) -> dict:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Não foi possível ler {path.name}: {error}") from error
    if not isinstance(document, dict):
        raise ValueError(f"{path.name}: o JSON precisa conter um objeto.")
    if not isinstance(document.get("questoes"), list):
        raise ValueError(f"{path.name}: campo 'questoes' ausente ou inválido.")
    prova_id = document.get("prova_id")
    if prova_id is None:
        raise ValueError(f"{path.name}: campo 'prova_id' ausente.")

    old_questions = document["questoes"]
    old_by_id = {
        int(question["qst_id"]): question
        for question in old_questions
        if isinstance(question, dict) and question.get("qst_id") is not None
    }
    html = fetch_html(prova_id)
    fresh_questions = parse_impressao(html, dict(NOMES_CAT), parse_gabarito(html))
    if not fresh_questions:
        raise ValueError(
            f"{path.name}: a página não retornou questões das seis matérias permitidas."
        )
    mesclar_metadados(fresh_questions, old_by_id)

    document["questoes"] = fresh_questions
    document["total"] = len(fresh_questions)
    document["instituicao"] = nome_instituicao_padrao(
        str(document.get("instituicao") or "")
    )
    document["baixado_em"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return document


def reprocessar_diretorio(
    diretorio_dados: str | Path = "data",
    *,
    dry_run: bool = False,
    diretorio_backup: str | Path | None = None,
    resume: bool = False,
    intervalo: float = 0.35,
    fetch_html: Callable[[int | str], str] | None = None,
) -> dict:
    data_dir = Path(diretorio_dados)
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Diretório de JSONs não encontrado: {data_dir}")
    files = sorted(data_dir.glob("*.json"))
    if not files:
        raise FileNotFoundError(f"Nenhum JSON encontrado em {data_dir}")
    if resume and diretorio_backup is None:
        raise ValueError("Informe --backup ao retomar um reprocessamento.")

    backup_dir = (
        Path(diretorio_backup)
        if diretorio_backup is not None
        else data_dir
        / "backups"
        / f"reprocessamento-{datetime.now().strftime('%Y%m%dT%H%M%S')}"
    )
    http = requests.Session() if fetch_html is None else None
    downloader = fetch_html or (lambda proof_id: baixar_html_prova(proof_id, http))
    report = {
        "arquivos_encontrados": len(files),
        "reprocessados": 0,
        "ignorados": 0,
        "falhas": [],
        "dry_run": dry_run,
        "backup": str(backup_dir) if not dry_run else None,
    }
    try:
        for index, path in enumerate(files, start=1):
            backup_path = backup_dir / path.name
            if (
                resume
                and backup_path.is_file()
                and path.stat().st_mtime_ns > backup_path.stat().st_mtime_ns
            ):
                report["ignorados"] += 1
                continue
            print(f"[{index}/{len(files)}] {path.name}", flush=True)
            try:
                updated = _reprocessar_documento(path, downloader)
            except (
                OSError,
                requests.RequestException,
                RuntimeError,
                ValueError,
            ) as error:
                report["falhas"].append(
                    {"arquivo": path.name, "erro": str(error)}
                )
                print(f"[erro] {path.name}: {error}", flush=True)
                if intervalo > 0:
                    time.sleep(intervalo)
                continue

            report["reprocessados"] += 1
            if not dry_run:
                backup_dir.mkdir(parents=True, exist_ok=True)
                if backup_path.exists():
                    raise FileExistsError(
                        f"Backup já existe e não será sobrescrito: {backup_path}"
                    )
                shutil.copy2(path, backup_path)
                gravar_json_atomico(path, updated)
            if intervalo > 0:
                time.sleep(intervalo)
    finally:
        if http is not None:
            http.close()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reprocessa todos os JSONs usando as páginas públicas das provas."
    )
    parser.add_argument("--data", default="data", help="Pasta com os JSONs originais.")
    parser.add_argument(
        "--backup",
        help="Pasta para cópias dos JSONs antes de sobrescrevê-los.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Baixa e valida tudo, mas não altera arquivos nem cria backups.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Retoma a partir dos backups existentes; exige --backup.",
    )
    args = parser.parse_args(argv)
    report = reprocessar_diretorio(
        args.data,
        dry_run=args.dry_run,
        diretorio_backup=args.backup,
        resume=args.resume,
    )
    print(
        f"Concluído: {report['reprocessados']}/{report['arquivos_encontrados']} "
        f"JSONs reprocessados; falhas: {len(report['falhas'])}."
    )
    if report["backup"]:
        print(f"Backups: {report['backup']}")
    return 1 if report["falhas"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
