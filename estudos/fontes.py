from __future__ import annotations

import copy
import glob
import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

CATEGORIAS = frozenset({2, 3, 4, 7, 10, 12})
NOMES_CAT = {
    1: "História",
    2: "Português",
    3: "Matemática",
    4: "Química",
    5: "Geografia",
    6: "Biologia",
    7: "Inglês",
    9: "Espanhol",
    10: "Física",
    11: "Filosofia",
    12: "Literatura",
    236: "Sociologia",
    241: "Arte",
    10696: "Educação Física",
}
VESTIBULARES = (
    "ITA",
    "IME",
    "AFA",
    "Escola Naval",
    "EsPCEx",
    "EFOMM",
    "FUVEST (USP)",
    "INSPER",
    "EEAR",
    "ESA",
    "UFPR",
    "UFRGS",
)
APP = "https://app.estuda.com"
CAMPOS_META = (
    "categorias_sub",
    "categorias_sub2",
    "categorias_sub3",
    "categorias_sub4",
    "tem_resolucao",
    "videos_apoio_count",
    "qst_data",
    "gabarito",
)


def slug(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", texto).strip("-").lower()


def nome_instituicao_padrao(nome: str) -> str:
    chave = slug(nome).replace("-", "")
    nomes = {slug(valor).replace("-", ""): valor for valor in VESTIBULARES}
    nomes.update({
        "fuvest": "FUVEST (USP)",
        "fuvestusp": "FUVEST (USP)",
        "espc": "EsPCEx",
        "espcex": "EsPCEx",
        "insper": "INSPER",
    })
    return nomes.get(chave, nome.strip())


def absolutizar(html: str) -> str:
    def trocar(match: re.Match[str]) -> str:
        atributo, url = match.group(1), match.group(2).strip()
        if url.startswith(("http://", "https://", "data:", "//")):
            return match.group(0)
        return f'{atributo}="{APP}/{url.lstrip("/")}"'

    return re.sub(r'(src|href)="([^"]+)"', trocar, html)


def html_interno(elemento: Any) -> str:
    if not elemento:
        return ""
    return absolutizar(elemento.decode_contents().strip()).strip()


def numero_questao(elemento: Any) -> int:
    heading = elemento.find("h3")
    if not heading:
        return 0
    match = re.search(
        r"Quest[aã]o\s+(\d+)",
        heading.get_text(" ", strip=True),
        re.IGNORECASE,
    )
    return int(match.group(1)) if match else 0


def _separar_pergunta(elemento: Any) -> tuple[Any, Any, Any]:
    principal = pre = pos = None
    for div in elemento.find_all("div", class_="pergunta"):
        classes = div.get("class") or []
        if "pergunta_base" in classes:
            continue
        if "pergunta_pre" in classes:
            pre = div
        elif "pergunta_pos" in classes:
            pos = div
        elif principal is None:
            principal = div

    if not _texto_de(principal) and pre is not None:
        principal, pre = pre, None
    return principal, pre, pos


def _texto_de(elemento: Any) -> str:
    return elemento.get_text(" ", strip=True) if elemento is not None else ""


def _ler_questao(elemento: Any, base: dict[str, Any] | None, nomes: dict[int, str]) -> dict[str, Any]:
    classes = elemento.get("class") or []
    category_id = next(
        (int(value[3:]) for value in classes if re.fullmatch(r"cat\d+", value)),
        None,
    )
    difficulty = next(
        (
            int(value[len("dificuldade"):])
            for value in classes
            if re.fullmatch(r"dificuldade\d", value)
        ),
        None,
    )
    question_type = int(elemento.get("tipo") or 1)

    principal, pre, pos = _separar_pergunta(elemento)
    html_pre = html_interno(pre)
    html_question = html_interno(principal)
    html_pos = html_interno(pos)

    options = []
    answers = elemento.find("div", class_="respostas")
    if answers:
        for label in answers.find_all("label", recursive=False):
            label = copy.copy(label)
            letter = label.find("span", class_="letra")
            if letter:
                letter.decompose()
            options.append(absolutizar(label.decode_contents().strip()))
    options += [""] * (6 - len(options))

    order = numero_questao(elemento)
    return {
        "qst_id": int(str(elemento["id"]).split("_")[-1]),
        "qst_ordem": order,
        "qst_tipo": question_type,
        "qst_dificuldade": difficulty,
        "qst_pergunta": html_question,
        "qst_pergunta_pre": html_pre,
        "qst_pergunta_pos": html_pos,
        "qst_pergunta_completa": "\n".join(
            part for part in (html_pre, html_question, html_pos) if part
        ),
        "qst_opcao0": options[0],
        "qst_opcao1": options[1],
        "qst_opcao2": options[2],
        "qst_opcao3": options[3],
        "qst_opcao4": options[4],
        "qst_opcao5": options[5],
        "questao_base": base,
        "categoria": {
            "qsc_id": category_id,
            "qsc_nome": nomes.get(category_id, f"Categoria {category_id}"),
        },
        "categorias_sub": [],
        "categorias_sub2": [],
        "categorias_sub3": [],
        "categorias_sub4": [],
        "tem_resolucao": None,
        "videos_apoio_count": None,
        "qst_data": None,
        "gabarito": None,
    }


def parse_gabarito(html: str) -> dict[int, str]:
    soup = BeautifulSoup(html, "html.parser")
    answers: dict[int, str] = {}
    for div in soup.select("div#gabarito div[id]"):
        ident = div.get("id", "")
        if not re.fullmatch(r"\d+", ident):
            continue
        letter = div.find("span", class_="float-right")
        text = " ".join(letter.get_text(" ", strip=True).lower().split()) if letter else ""
        if "anulada" in text:
            answers[int(ident)] = "anulada"
        elif text:
            answers[int(ident)] = text.split(" ")[0]
    return answers


def parse_impressao(
    html: str,
    nomes: dict[int, str] | None = None,
    gabarito: dict[int, str] | None = None,
) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    names = nomes or NOMES_CAT
    answers = gabarito or {}
    bases: dict[str, dict[str, Any]] = {}

    for element in soup.find_all("div", attrs={"id": True}):
        ident = str(element["id"])
        if ident.startswith("text_base_"):
            text = element.find("div", class_="pergunta_base")
            bases[ident[len("text_base_"):]] = {
                "qsb_id": int(ident.split("_")[-1]),
                "qsb_texto": html_interno(text),
            }

    questions = {}
    for element in soup.find_all("div", attrs={"id": True}):
        ident = str(element["id"])
        if not ident.startswith("d_questao_"):
            continue
        base_id = str(element.get("data-text-base") or "").strip()
        base = bases.get(base_id)
        question = _ler_questao(
            element,
            copy.deepcopy(base) if base is not None else None,
            names,
        )
        question["gabarito"] = answers.get(question["qst_id"])
        if question["categoria"]["qsc_id"] in CATEGORIAS:
            questions[question["qst_id"]] = question

    return sorted(questions.values(), key=lambda item: (item["qst_ordem"], item["qst_id"]))


def mesclar_metadados(
    questoes: list[dict[str, Any]],
    antigas: dict[int, dict[str, Any]],
) -> None:
    for question in questoes:
        previous = antigas.get(question["qst_id"])
        if not previous:
            continue
        for field in CAMPOS_META:
            if not question.get(field) and previous.get(field):
                question[field] = previous[field]


def normalizar_arquivos_locais(diretorio: str | Path = "data") -> int:
    files = sorted(glob.glob(os.path.join(str(diretorio), "*.json")))
    changed = 0
    for filename in files:
        path = Path(filename)
        document = json.loads(path.read_text(encoding="utf-8"))
        questions = document.get("questoes", [])
        filtered = []
        for question in questions:
            category_id = (question.get("categoria") or {}).get("qsc_id")
            try:
                category_id = int(category_id)
            except (TypeError, ValueError):
                continue
            if category_id in CATEGORIAS:
                filtered.append(question)
        institution = nome_instituicao_padrao(
            str(document.get("instituicao") or "")
        )
        if filtered != questions or institution != document.get("instituicao"):
            document["questoes"] = filtered
            document["total"] = len(filtered)
            document["instituicao"] = institution
            path.write_text(
                json.dumps(document, ensure_ascii=False, indent=1),
                encoding="utf-8",
            )
            changed += 1
        print(
            f"[n] {path.name}: {len(filtered)}/{len(questions)} questões | "
            f"{institution}"
        )
    print(f"\nConcluído: {changed} de {len(files)} arquivos atualizados.")
    return changed
