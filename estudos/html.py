from __future__ import annotations

from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .latex import extrair_expressao_url_formula, normalizar_url_formula
from .models import ManifestoProva, Questao

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = PROJECT_ROOT / "templates"


def _sanitizar_html(value: str | None) -> str:
    if not value:
        return ""
    soup = BeautifulSoup(value, "html.parser")
    for tag in soup.find_all(["script", "iframe", "object", "embed", "form"]):
        tag.decompose()
    for tag in soup.find_all(True):
        for attribute in list(tag.attrs):
            attr = attribute.casefold()
            content = tag.attrs[attribute]
            if attr.startswith("on"):
                del tag.attrs[attribute]
            elif attr == "style" and any(
                forbidden in str(content).casefold()
                for forbidden in ("url(", "expression", "javascript:")
            ):
                del tag.attrs[attribute]
        for attribute in ("src", "href"):
            reference = tag.get(attribute)
            if reference:
                reference = str(reference).strip()
                parsed = urlparse(reference)
                if parsed.scheme and parsed.scheme not in {"http", "https", "data"}:
                    del tag.attrs[attribute]
                elif (
                    attribute == "src"
                    and not parsed.scheme
                    and not str(reference).startswith("//")
                ):
                    local_path = (PROJECT_ROOT / str(reference).split("?", 1)[0]).resolve()
                    tag[attribute] = (
                        local_path.as_uri()
                        if local_path.is_file()
                        else urljoin("https://app.estuda.com/", str(reference))
                    )
                elif attribute == "src":
                    reference = normalizar_url_formula(reference)
                    tag[attribute] = reference
        if tag.name == "img":
            tag["loading"] = "eager"
            latex = extrair_expressao_url_formula(str(tag.get("src", "")))
            if latex is not None:
                tag["alt"] = latex.strip("$")
                classes = list(tag.get("class") or [])
                if "formula" not in classes:
                    classes.append("formula")
                tag["class"] = classes
    return str(soup)


def renderizar_html(
    questoes: list[Questao],
    manifesto: ManifestoProva,
    html_path: str | Path,
    preservar_numeracao_fonte: bool = False,
) -> None:
    environment = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(("html", "xml")),
    )
    template = environment.get_template("prova.html")
    rendered = template.render(
        prova_id=manifesto.prova_id,
        criada_em=manifesto.criada_em,
        questoes=[
            {
                "numero": (
                    question.numero_na_prova
                    if preservar_numeracao_fonte and question.numero_na_prova
                    else index
                ),
                "instituicao": question.instituicao,
                "ano": question.ano,
                "tipo": question.tipo,
                "disciplina": question.disciplina,
                "enunciado": _sanitizar_html(question.texto_base_html)
                + _sanitizar_html(question.enunciado_html),
                "alternativas": [
                    {"letra": alternative.letra, "html": _sanitizar_html(alternative.html)}
                    for alternative in question.alternativas
                ],
            }
            for index, question in enumerate(questoes, start=1)
        ],
    )
    destination = Path(html_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(rendered, encoding="utf-8")


