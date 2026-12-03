from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup


def _image_sources(value: Any) -> list[str]:
    if not isinstance(value, str) or "<" not in value:
        return []
    soup = BeautifulSoup(value, "html.parser")
    return [str(tag.get("src")).strip() for tag in soup.find_all("img") if tag.get("src")]


def _normalized_fingerprint(question: dict[str, Any]) -> str:
    fields = [question.get("qst_pergunta_completa") or question.get("qst_pergunta") or ""]
    fields.extend(question.get(f"qst_opcao{i}") or "" for i in range(6))
    visible = " ".join(
        BeautifulSoup(" ".join(fields), "html.parser").get_text(" ", strip=True).casefold().split()
    )
    return hashlib.sha256(visible.encode("utf-8")).hexdigest()


def _check_url(url: str) -> tuple[str, int | None, str | None]:
    try:
        response = requests.get(url, stream=True, timeout=(5, 12))
        status = response.status_code
        response.close()
        return url, status, None
    except requests.RequestException as error:
        return url, None, str(error)


def _file_url_path(reference: str) -> Path:
    parsed = urlparse(reference)
    path = unquote(parsed.path)
    if parsed.netloc:
        path = f"//{parsed.netloc}{path}"
    if os.name == "nt" and re.match(r"^/[A-Za-z]:", path):
        path = path[1:]
    return Path(path)


def auditar_catalogo(data_dir: str | Path, verificar_imagens_remotas: bool = False) -> dict[str, Any]:
    root = Path(data_dir)
    files = sorted(root.glob("*.json"))
    report: dict[str, Any] = {
        "schema_version": 1,
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "diretorio": str(root),
        "verificacao_remota_imagens": verificar_imagens_remotas,
        "arquivos": {"encontrados": len(files), "invalidos": []},
        "questoes": 0,
        "tipos": {},
        "dificuldades_por_tipo": {},
        "gabaritos_por_tipo": {},
        "categorias_ausentes": 0,
        "questoes_sem_id": [],
        "duplicatas_por_id": [],
        "duplicatas_por_conteudo": [],
        "gabarito_valores_por_tipo": {},
        "gabaritos_objetivos_invalidos": [],
        "categorias_sem_subtopicos": 0,
        "imagens": {
            "referencias": 0,
            "remotas_unicas": 0,
            "relativas_convertidas_para_remotas": 0,
            "locais_unicas": 0,
            "locais_quebradas": [],
            "remotas_nao_verificadas": 0,
            "remotas_quebradas": [],
            "status_remoto": {},
        },
    }

    types: Counter[str] = Counter()
    difficulties: dict[str, Counter[str]] = defaultdict(Counter)
    answers: dict[str, Counter[str]] = defaultdict(Counter)
    answer_values: dict[str, Counter[str]] = defaultdict(Counter)
    id_locations: dict[str, list[str]] = defaultdict(list)
    content_locations: dict[str, list[str]] = defaultdict(list)
    remote_urls: set[str] = set()
    local_urls: set[str] = set()
    source_fields = (
        "qst_pergunta_pre",
        "qst_pergunta",
        "qst_pergunta_pos",
        "qst_pergunta_completa",
        "qst_opcao0",
        "qst_opcao1",
        "qst_opcao2",
        "qst_opcao3",
        "qst_opcao4",
        "qst_opcao5",
    )
    for path in files:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            report["arquivos"]["invalidos"].append({"arquivo": path.name, "erro": str(error)})
            continue
        for question in document.get("questoes", []):
            if not isinstance(question, dict):
                continue
            report["questoes"] += 1
            raw_type = str(question.get("qst_tipo", "ausente"))
            types[raw_type] += 1
            difficulties[raw_type][str(question.get("qst_dificuldade", "ausente"))] += 1
            key = question.get("gabarito")
            if key is None or str(key).strip() == "":
                key_status = "ausente"
            elif str(key).casefold() == "anulada":
                key_status = "anulada"
            elif raw_type == "1":
                key_status = "disponivel_objetiva"
            else:
                key_status = "presente_tipo_nao_objetivo"
            answers[raw_type][key_status] += 1
            if key is not None and str(key).strip():
                answer_values[raw_type][str(key).strip().casefold()] += 1
            if raw_type == "1" and key_status == "disponivel_objetiva":
                valid_letters = {letter.casefold() for letter in "ABCDE"}
                key_parts = {
                    part.strip().casefold()
                    for part in re.split(r"[,;/\s]+", str(key))
                    if part.strip()
                }
                if not key_parts or not key_parts <= valid_letters:
                    report["gabaritos_objetivos_invalidos"].append(
                        {"arquivo": path.name, "qst_id": question.get("qst_id"), "valor": key}
                    )

            category = question.get("categoria") or {}
            if not category.get("qsc_id") or not category.get("qsc_nome"):
                report["categorias_ausentes"] += 1
            if not any(question.get(f"categorias_sub{suffix}") for suffix in ("", "2", "3", "4")):
                report["categorias_sem_subtopicos"] += 1

            qid = question.get("qst_id")
            if qid is None:
                report["questoes_sem_id"].append(path.name)
            else:
                id_locations[str(qid)].append(path.name)
            content_locations[_normalized_fingerprint(question)].append(
                f"{path.name}#qst_id={qid}"
            )

            image_refs = []
            if isinstance(question.get("questao_base"), dict):
                image_refs.extend(_image_sources(question["questao_base"].get("qsb_texto")))
            for field in source_fields:
                image_refs.extend(_image_sources(question.get(field)))
            for ref in image_refs:
                report["imagens"]["referencias"] += 1
                parsed = urlparse(ref)
                if parsed.scheme in {"http", "https"} and parsed.netloc:
                    remote_urls.add(ref)
                elif parsed.scheme == "data":
                    continue
                elif parsed.scheme == "file":
                    local_path = _file_url_path(ref)
                    if local_path.is_file():
                        local_urls.add(str(local_path.resolve()))
                    else:
                        report["imagens"]["locais_quebradas"].append(
                            {
                                "arquivo": path.name,
                                "qst_id": question.get("qst_id"),
                                "url": ref,
                            }
                        )
                elif ref.startswith("//"):
                    remote_urls.add("https:" + ref)
                elif parsed.scheme:
                    local_urls.add(ref)
                else:
                    local_path = (path.parent / ref.split("#", 1)[0].split("?", 1)[0]).resolve()
                    if local_path.is_file():
                        local_urls.add(str(local_path))
                    else:
                        remote_urls.add(urljoin("https://app.estuda.com/", ref))
                        report["imagens"]["relativas_convertidas_para_remotas"] += 1

    report["tipos"] = dict(sorted(types.items()))
    report["dificuldades_por_tipo"] = {
        key: dict(sorted(counter.items())) for key, counter in sorted(difficulties.items())
    }
    report["gabaritos_por_tipo"] = {
        key: dict(sorted(counter.items())) for key, counter in sorted(answers.items())
    }
    report["gabarito_valores_por_tipo"] = {
        key: dict(sorted(counter.items())) for key, counter in sorted(answer_values.items())
    }
    report["duplicatas_por_id"] = [
        {"id_fonte": qid, "arquivos": sorted(names)}
        for qid, names in sorted(id_locations.items())
        if len(names) > 1
    ]
    report["duplicatas_por_conteudo"] = [
        {"fingerprint": fingerprint, "ocorrencias": locations}
        for fingerprint, locations in sorted(content_locations.items())
        if len(locations) > 1 and fingerprint != hashlib.sha256(b"").hexdigest()
    ]
    report["imagens"]["remotas_unicas"] = len(remote_urls)
    report["imagens"]["locais_unicas"] = len(local_urls)

    if verificar_imagens_remotas:
        statuses: Counter[str] = Counter()
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = {executor.submit(_check_url, url): url for url in sorted(remote_urls)}
            for future in as_completed(futures):
                url, status, error = future.result()
                label = str(status) if status is not None else "erro_conexao"
                statuses[label] += 1
                if status is None or status >= 400:
                    report["imagens"]["remotas_quebradas"].append(
                        {"url": url, "status": status, "erro": error}
                    )
        report["imagens"]["status_remoto"] = dict(sorted(statuses.items()))
    else:
        report["imagens"]["remotas_nao_verificadas"] = len(remote_urls)

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Audita os arquivos JSON da base de questões.")
    parser.add_argument("--data", default="data", help="Diretório com os JSON originais.")
    parser.add_argument("--saida", default="data/auditorias/auditoria_catalogo.json")
    parser.add_argument(
        "--verificar-imagens-remotas",
        action="store_true",
        help="Testa URLs remotas únicas (poucas conexões simultâneas; pode demorar).",
    )
    args = parser.parse_args()
    report = auditar_catalogo(args.data, args.verificar_imagens_remotas)
    output = Path(args.saida)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {
        "arquivos": report["arquivos"]["encontrados"],
        "questoes": report["questoes"],
        "tipos": report["tipos"],
        "categorias_ausentes": report["categorias_ausentes"],
        "duplicatas_por_id": len(report["duplicatas_por_id"]),
        "duplicatas_por_conteudo": len(report["duplicatas_por_conteudo"]),
        "imagens_remotas": report["imagens"]["remotas_unicas"],
        "imagens_locais_quebradas": len(report["imagens"]["locais_quebradas"]),
        "relatorio": str(output),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
