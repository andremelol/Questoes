from __future__ import annotations

import argparse
import html
import json
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import requests

_IMAGE_TAG = re.compile(
    r"""<img\b(?:[^>"']|"[^"]*"|'[^']*')*>""",
    re.IGNORECASE,
)
_SRC_ATTRIBUTE = re.compile(
    r"""\bsrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""",
    re.IGNORECASE,
)
_RAW_LATEX = re.compile(
    r"\\\(|\\\[|\$\$|\\(?:frac|sqrt|begin|end|sum|int|prod|alpha|beta|gamma|theta)\b"
)
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def extrair_expressao_url_formula(url: str) -> str | None:
    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    if "latex" in query:
        return query["latex"][0]
    if (
        parsed.hostname
        and parsed.hostname.casefold().endswith("codecogs.com")
        and parsed.path.casefold().endswith(".latex")
    ):
        return unquote(parsed.query)
    return None


def normalizar_url_formula(url: str) -> str:
    parsed = urlparse(url)
    if (
        parsed.scheme.casefold() == "http"
        and parsed.hostname
        and parsed.hostname.casefold().endswith("codecogs.com")
    ):
        return "https:" + url[len("http:"):]
    return url


def _erro_de_grupos(tex: str) -> str | None:
    depth = 0
    escaped = False
    for character in tex:
        if escaped:
            escaped = False
            continue
        if character == "\\":
            escaped = True
        elif character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth < 0:
                return "chave de fechamento sem abertura"
    if depth:
        return "chave de abertura sem fechamento"
    return None


def _iterar_campos_questao(questao: dict[str, Any]):
    prompt_fields = (
        "qst_pergunta_pre",
        "qst_pergunta",
        "qst_pergunta_pos",
    )
    has_prompt = any(questao.get(field) for field in prompt_fields)
    for field in prompt_fields:
        if questao.get(field):
            yield field, questao[field]
    if not has_prompt and questao.get("qst_pergunta_completa"):
        yield "qst_pergunta_completa", questao["qst_pergunta_completa"]
    for index in range(6):
        field = f"qst_opcao{index}"
        if questao.get(field):
            yield field, questao[field]
    base = questao.get("questao_base")
    if isinstance(base, dict) and base.get("qsb_texto"):
        yield "questao_base.qsb_texto", base["qsb_texto"]


def _imagens_html(value: str):
    for tag in _IMAGE_TAG.findall(value):
        match = _SRC_ATTRIBUTE.search(tag)
        if match:
            source = next((part for part in match.groups() if part is not None), "")
            yield html.unescape(source), tag
        else:
            yield "", tag


def _validar_recurso_remoto(url: str) -> dict[str, Any] | None:
    try:
        response = requests.get(url, timeout=(5, 20))
    except requests.RequestException as error:
        return {"url": url, "erro": str(error)}
    try:
        if response.status_code >= 400:
            return {"url": url, "status": response.status_code, "erro": "HTTP"}
        content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
        content = response.content
        if content_type == "image/svg+xml" or content.lstrip().startswith(b"<svg"):
            try:
                root = ET.fromstring(content)
            except ET.ParseError as error:
                return {"url": url, "erro": f"SVG inválido: {error}"}
            if root.tag.rsplit("}", 1)[-1].casefold() != "svg":
                return {"url": url, "erro": "o recurso não contém elemento SVG"}
        elif content_type == "image/png" or content.startswith(_PNG_SIGNATURE):
            if not content.startswith(_PNG_SIGNATURE):
                return {"url": url, "erro": "assinatura PNG inválida"}
        elif not content_type.startswith("image/"):
            return {"url": url, "erro": f"tipo de conteúdo inesperado: {content_type or 'ausente'}"}
        return None
    finally:
        response.close()


def validar_jsons_latex(
    diretorio_dados: str | Path = "data",
    *,
    verificar_remoto: bool = False,
    concorrencia: int = 4,
) -> dict[str, Any]:
    root = Path(diretorio_dados)
    if not root.is_dir():
        raise FileNotFoundError(f"Diretório de JSONs não encontrado: {root}")
    files = sorted(root.glob("*.json"))
    report: dict[str, Any] = {
        "diretorio": str(root),
        "arquivos": len(files),
        "questoes": 0,
        "imagens_formula": 0,
        "urls_formula_unicas": 0,
        "problemas_estruturais": [],
        "latex_textual_sem_renderizador": [],
        "arquivos_invalidos": [],
        "verificacao_remota": verificar_remoto,
        "recursos_remotos_verificados": 0,
        "recursos_remotos_quebrados": [],
    }
    formula_urls: set[str] = set()

    for path in files:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            report["arquivos_invalidos"].append(
                {"arquivo": path.name, "erro": str(error)}
            )
            continue
        if not isinstance(document, dict):
            report["arquivos_invalidos"].append(
                {"arquivo": path.name, "erro": "raiz do JSON não é um objeto"}
            )
            continue

        for question in document.get("questoes", []):
            if not isinstance(question, dict):
                continue
            report["questoes"] += 1
            qid = question.get("qst_id")
            for field, value in _iterar_campos_questao(question):
                if not isinstance(value, str):
                    continue
                visible_text = html.unescape(re.sub(r"<[^>]*>", " ", value))
                if _RAW_LATEX.search(visible_text):
                    report["latex_textual_sem_renderizador"].append(
                        {
                            "arquivo": path.name,
                            "qst_id": qid,
                            "campo": field,
                        }
                    )

                for source, tag in _imagens_html(value):
                    if not source:
                        report["problemas_estruturais"].append(
                            {
                                "arquivo": path.name,
                                "qst_id": qid,
                                "campo": field,
                                "problema": "imagem sem atributo src",
                            }
                        )
                        continue
                    expression = extrair_expressao_url_formula(source)
                    if expression is None:
                        continue
                    report["imagens_formula"] += 1
                    formula_url = normalizar_url_formula(source)
                    formula_urls.add(formula_url)
                    if not expression.strip():
                        issue = "expressão LaTeX vazia"
                    else:
                        issue = _erro_de_grupos(expression)
                    if issue:
                        report["problemas_estruturais"].append(
                            {
                                "arquivo": path.name,
                                "qst_id": qid,
                                "campo": field,
                                "url": formula_url,
                                "problema": issue,
                            }
                        )

    report["urls_formula_unicas"] = len(formula_urls)
    if verificar_remoto and formula_urls:
        with ThreadPoolExecutor(max_workers=max(1, concorrencia)) as executor:
            futures = {
                executor.submit(_validar_recurso_remoto, url): url
                for url in sorted(formula_urls)
            }
            for future in as_completed(futures):
                report["recursos_remotos_verificados"] += 1
                problem = future.result()
                if problem:
                    report["recursos_remotos_quebrados"].append(problem)

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Valida fórmulas e referências LaTeX nos JSONs."
    )
    parser.add_argument("--data", default="data")
    parser.add_argument("--output", default="data/auditorias/latex_validation.json")
    parser.add_argument(
        "--remote",
        action="store_true",
        help="Também verifica URL e conteúdo dos SVGs/PNG externos; pode demorar.",
    )
    args = parser.parse_args(argv)
    report = validar_jsons_latex(args.data, verificar_remoto=args.remote)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "arquivos": report["arquivos"],
        "questoes": report["questoes"],
        "imagens_formula": report["imagens_formula"],
        "urls_formula_unicas": report["urls_formula_unicas"],
        "problemas_estruturais": len(report["problemas_estruturais"]),
        "latex_textual_sem_renderizador": len(report["latex_textual_sem_renderizador"]),
        "recursos_remotos_quebrados": len(report["recursos_remotos_quebrados"]),
        "relatorio": str(output),
    }, ensure_ascii=False, indent=2))
    return int(bool(
        report["arquivos_invalidos"]
        or report["problemas_estruturais"]
        or report["latex_textual_sem_renderizador"]
        or report["recursos_remotos_quebrados"]
    ))


if __name__ == "__main__":
    raise SystemExit(main())
