from __future__ import annotations

import copy
import re
import unicodedata
from typing import Any

from bs4 import BeautifulSoup

from .config import APP, DIFICULDADES, DISCIPLINAS, INSTITUICOES


def _texto(elemento: Any) -> str:
    return elemento.get_text(" ", strip=True) if elemento is not None else ""


def _normalizar_espacos(texto: str) -> str:
    return " ".join(texto.split())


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
    match = re.search(r"Quest[aã]o\s+(\d+)", _texto(heading), re.IGNORECASE)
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

    if not _texto(principal) and pre is not None:
        principal, pre = pre, None
    return principal, pre, pos


def _letra_alternativa(label: Any, indice: int) -> str:
    span = label.find("span", class_="letra")
    if span:
        texto = re.sub(r"[^A-Za-z]", "", _texto(span))
        if texto:
            return texto[0].upper()
    return chr(ord("A") + indice)


def _alternativas(elemento: Any) -> list[dict[str, str]]:
    respostas = elemento.find("div", class_="respostas")
    if not respostas:
        return []
    alternativas: list[dict[str, str]] = []
    for indice, label in enumerate(respostas.find_all("label", recursive=False)):
        label = copy.copy(label)
        letra = _letra_alternativa(label, indice)
        span = label.find("span", class_="letra")
        if span:
            span.decompose()
        html = absolutizar(label.decode_contents().strip())
        alternativas.append({"letra": letra, "html": html})
    return alternativas


def _id_questao(elemento: Any) -> int | None:
    ident = str(elemento.get("id") or "")
    if ident.startswith("d_questao_"):
        try:
            return int(ident.rsplit("_", 1)[-1])
        except ValueError:
            return None
    return None


def _categoria(elemento: Any) -> int | None:
    for classe in elemento.get("class") or []:
        match = re.fullmatch(r"cat(\d+)", classe)
        if match:
            return int(match.group(1))
    return None


def _dificuldade(elemento: Any) -> int | None:
    for classe in elemento.get("class") or []:
        match = re.fullmatch(r"dificuldade(\d)", classe)
        if match:
            return int(match.group(1))
    return None


def _tipo(valor: Any) -> str:
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        numero = 1
    if numero == 2:
        return "discursiva"
    if numero == 1:
        return "objetiva"
    return "desconhecida"


def parse_gabarito(html: str) -> dict[int, str]:
    soup = BeautifulSoup(html, "html.parser")
    gabarito: dict[int, str] = {}
    container = soup.find("div", id="gabarito")
    if not container:
        return gabarito

    for div in container.find_all("div", id=True):
        ident = str(div.get("id") or "")
        if not ident.isdigit():
            continue
        span = div.find("span", class_="float-right")
        texto = _normalizar_espacos(_texto(span)).casefold()
        if not texto:
            continue
        if "anulada" in texto:
            gabarito[int(ident)] = "anulada"
            continue
        letra = re.search(r"\b([a-e])\b", texto)
        if letra:
            gabarito[int(ident)] = letra.group(1)
    return gabarito


def _ler_questao(
    elemento: Any,
    base: dict[str, Any] | None,
    gabarito: dict[int, str],
) -> dict[str, Any] | None:
    qst_id = _id_questao(elemento)
    if qst_id is None:
        return None

    categoria_id = _categoria(elemento)
    dificuldade_fonte = _dificuldade(elemento)
    tipo_fonte = elemento.get("tipo") or 1
    principal, pre, pos = _separar_pergunta(elemento)

    enunciado = "\n".join(
        parte for parte in (html_interno(pre), html_interno(principal), html_interno(pos)) if parte
    ).strip()

    disciplina = DISCIPLINAS.get(categoria_id or 0)
    if disciplina is None and categoria_id is not None:
        disciplina = f"Categoria {categoria_id}"

    return {
        "qst_id": qst_id,
        "numero": numero_questao(elemento),
        "tipo": _tipo(tipo_fonte),
        "tipo_fonte": int(tipo_fonte) if str(tipo_fonte).isdigit() else tipo_fonte,
        "dificuldade": DIFICULDADES.get(dificuldade_fonte) if dificuldade_fonte is not None else None,
        "dificuldade_fonte": dificuldade_fonte,
        "disciplina_id": categoria_id,
        "disciplina": disciplina,
        "texto_base_html": base.get("qsb_texto") if base else None,
        "texto_base_id": base.get("qsb_id") if base else None,
        "enunciado_html": enunciado,
        "alternativas": _alternativas(elemento),
        "gabarito": gabarito.get(qst_id),
        "topicos": [],
    }


def metadados_impressao(
    html: str,
    *,
    instituicao: str | None = None,
    ano: int | None = None,
    fase: str | None = None,
) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    titulo = ""
    if soup.find("h1"):
        titulo = _normalizar_espacos(_texto(soup.find("h1")))
    titulo = re.sub(r"^Quest[oõ]es\s+", "", titulo, flags=re.IGNORECASE).strip()

    if instituicao is None:
        for nome in INSTITUICOES:
            if nome.casefold() in titulo.casefold():
                instituicao = nome
                break

    ano_encontrado = re.search(r"\b(19\d{2}|20\d{2})\b", titulo)
    if ano is None and ano_encontrado:
        ano = int(ano_encontrado.group(1))

    fase_titulo = ""
    if ano_encontrado:
        fase_titulo = titulo[ano_encontrado.end():].strip(" -–—")
    if not fase and fase_titulo:
        fase = fase_titulo

    return {
        "titulo": titulo or None,
        "instituicao": instituicao,
        "ano": ano,
        "fase": fase or None,
    }


def parse_impressao(
    html: str,
    gabarito: dict[int, str] | None = None,
) -> list[dict[str, Any]]:
    """Extrai todas as questões da página pública, sem filtrar disciplinas."""
    soup = BeautifulSoup(html, "html.parser")
    respostas = gabarito if gabarito is not None else parse_gabarito(html)

    bases: dict[str, dict[str, Any]] = {}
    for elemento in soup.find_all("div", id=True):
        ident = str(elemento.get("id") or "")
        if ident.startswith("text_base_"):
            texto = elemento.find("div", class_="pergunta_base")
            try:
                base_id = int(ident.rsplit("_", 1)[-1])
            except ValueError:
                continue
            bases[ident[len("text_base_"):]] = {
                "qsb_id": base_id,
                "qsb_texto": html_interno(texto),
            }

    questoes: list[dict[str, Any]] = []
    for elemento in soup.find_all("div", id=True):
        ident = str(elemento.get("id") or "")
        if not ident.startswith("d_questao_"):
            continue
        base_id = str(elemento.get("data-text-base") or "").strip()
        base = bases.get(base_id)
        questao = _ler_questao(
            elemento,
            copy.deepcopy(base) if base is not None else None,
            respostas,
        )
        if questao is not None:
            questoes.append(questao)

    questoes.sort(key=lambda item: (item["numero"] or 10**9, item["qst_id"]))
    for indice, questao in enumerate(questoes, start=1):
        if not questao["numero"]:
            questao["numero"] = indice
    return questoes


def parse_prova(
    html: str,
    *,
    instituicao: str | None = None,
    instituicao_id: int | None = None,
    prova_id: int | str | None = None,
    ano: int | None = None,
    fase: str | None = None,
) -> dict[str, Any]:
    metadados = metadados_impressao(
        html,
        instituicao=instituicao,
        ano=ano,
        fase=fase,
    )
    questoes = parse_impressao(html)
    return {
        "schema_version": 2,
        "instituicao": metadados["instituicao"],
        "instituicao_id": instituicao_id,
        "prova_id": prova_id,
        "ano": metadados["ano"],
        "fase": metadados["fase"],
        "titulo": metadados["titulo"],
        "total": len(questoes),
        "questoes": questoes,
    }


def slug(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", texto).strip("-").lower()
