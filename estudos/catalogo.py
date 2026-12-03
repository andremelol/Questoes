from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from .config import normalizar_nome_instituicao
from .fontes import CATEGORIAS
from .models import Alternativa, Questao, Resposta, Topico


class ErroCatalogo(ValueError):
    pass


def _tipo(raw: Any) -> str:
    if raw == 1 or str(raw).casefold() in {"1", "objetiva", "multipla escolha", "múltipla escolha"}:
        return "objetiva"
    if raw == 2 or str(raw).casefold() in {"2", "discursiva"}:
        return "discursiva"
    return "desconhecida"


def _topicos(raw: dict[str, Any]) -> list[Topico]:
    if isinstance(raw.get("topicos"), list):
        resultado: list[Topico] = []
        for indice, item in enumerate(raw["topicos"], start=1):
            if isinstance(item, str) and item.strip():
                resultado.append(Topico(nivel=1, nome=item.strip()))
            elif isinstance(item, dict) and item.get("nome"):
                resultado.append(
                    Topico(
                        nivel=int(item.get("nivel") or indice),
                        id=item.get("id"),
                        nome=str(item["nome"]),
                    )
                )
        return resultado

    resultado = []
    for level, field, id_field, name_field in (
        (1, "categorias_sub", "qss_id", "qss_nome"),
        (2, "categorias_sub2", "qs2_id", "qs2_nome"),
        (3, "categorias_sub3", "qs3_id", "qs3_nome"),
        (4, "categorias_sub4", "qs4_id", "qs4_nome"),
    ):
        for item in raw.get(field) or []:
            name = item.get(name_field)
            if name:
                resultado.append(Topico(nivel=level, id=item.get(id_field), nome=name))
    return resultado


def _alternativas(raw: dict[str, Any]) -> list[Alternativa]:
    if isinstance(raw.get("alternativas"), list):
        return [
            Alternativa(
                letra=str(item.get("letra") or chr(ord("A") + indice)).strip().upper(),
                html=str(item.get("html") or ""),
            )
            for indice, item in enumerate(raw["alternativas"])
            if isinstance(item, dict) and str(item.get("html") or "").strip()
        ]

    alternativas = []
    for indice in range(6):
        html = raw.get(f"qst_opcao{indice}") or ""
        if str(html).strip():
            alternativas.append(Alternativa(letra=chr(ord("A") + indice), html=html))
    return alternativas


def _enunciado(raw: dict[str, Any]) -> str:
    if "enunciado_html" in raw:
        return str(raw.get("enunciado_html") or "")
    partes = [
        raw.get("qst_pergunta_pre") or "",
        raw.get("qst_pergunta") or "",
        raw.get("qst_pergunta_pos") or "",
    ]
    texto = "\n".join(parte for parte in partes if str(parte).strip())
    return texto or str(raw.get("qst_pergunta_completa") or "")


def _texto_base(raw: dict[str, Any]) -> str | None:
    if "texto_base_html" in raw:
        return raw.get("texto_base_html") or None
    base = raw.get("questao_base")
    if isinstance(base, dict):
        return base.get("qsb_texto") or None
    return None


def _resposta(raw: dict[str, Any], tipo: str) -> Resposta:
    answer_key = raw.get("gabarito")
    if answer_key in (None, ""):
        return Resposta(valor=None, status="indisponivel")
    if str(answer_key).casefold() == "anulada":
        return Resposta(valor=None, status="anulada")
    if tipo == "objetiva":
        return Resposta(valor=str(answer_key).strip().upper(), status="disponivel")
    return Resposta(valor=None, status="nao_aplicavel")


def normalizar_questao(raw: dict[str, Any], prova: dict[str, Any], arquivo: str) -> Questao:
    source_id = raw.get("qst_id")
    if source_id is None:
        raise ErroCatalogo(f"Questão sem qst_id em {arquivo}.")

    tipo_fonte = raw.get("tipo_fonte", raw.get("qst_tipo"))
    tipo = _tipo(raw.get("tipo", tipo_fonte))
    alternativas = _alternativas(raw)
    enunciado = _enunciado(raw)
    texto_base = _texto_base(raw)

    fingerprint_source = " ".join(
        [texto_base or "", enunciado, *(alternativa.html for alternativa in alternativas)]
    )
    fingerprint_text = " ".join(
        BeautifulSoup(fingerprint_source, "html.parser")
        .get_text(" ", strip=True)
        .casefold()
        .split()
    )
    fingerprint = (
        hashlib.sha256(fingerprint_text.encode("utf-8")).hexdigest()
        if fingerprint_text
        else None
    )

    try:
        year = int(prova["ano"]) if prova.get("ano") is not None else None
    except (TypeError, ValueError):
        year = None

    disciplina_id = raw.get("disciplina_id")
    if disciplina_id is None:
        categoria = raw.get("categoria") or {}
        disciplina_id = categoria.get("qsc_id")
    try:
        disciplina_id = int(disciplina_id) if disciplina_id is not None else None
    except (TypeError, ValueError):
        disciplina_id = None

    disciplina = raw.get("disciplina") or (raw.get("categoria") or {}).get("qsc_nome")

    return Questao(
        schema_version=2,
        questao_id=f"estuda:{source_id}",
        id_fonte=source_id,
        instituicao=normalizar_nome_instituicao(
            str(prova.get("instituicao") or "Desconhecida")
        ),
        instituicao_id=prova.get("instituicao_id"),
        ano=year,
        fase=str(prova.get("fase")) if prova.get("fase") is not None else None,
        prova_id=prova.get("prova_id"),
        numero_na_prova=raw.get("numero", raw.get("qst_ordem")) or 0,
        tipo_fonte=tipo_fonte,
        tipo=tipo,
        dificuldade_fonte=raw.get("dificuldade_fonte", raw.get("qst_dificuldade")),
        disciplina_id=disciplina_id,
        disciplina=str(disciplina) if disciplina else None,
        topicos=_topicos(raw),
        enunciado_html=enunciado,
        texto_base_html=texto_base,
        alternativas=alternativas,
        gabarito=_resposta(raw, tipo),
        fonte_arquivo=arquivo,
        fingerprint=fingerprint,
        original=raw,
    )


class CatalogoQuestoes:
    def __init__(self, questoes: list[Questao]):
        index: dict[str, Questao] = {}
        duplicates: list[str] = []
        for question in questoes:
            if question.questao_id in index:
                previous = index[question.questao_id]
                same_source = (
                    previous.original == question.original
                    and previous.instituicao == question.instituicao
                    and previous.prova_id == question.prova_id
                    and previous.ano == question.ano
                )
                if same_source:
                    duplicates.append(question.questao_id)
                    continue
                raise ErroCatalogo(
                    f"ID de questão {question.questao_id} aparece com conteúdo ou "
                    "origem diferentes; consulte o relatório de auditoria."
                )
            index[question.questao_id] = question
        self.questoes = list(index.values())
        self._por_id = index
        self.duplicatas_ignoradas = duplicates

    def obter(self, questao_id: str) -> Questao:
        try:
            return self._por_id[questao_id]
        except KeyError as error:
            raise KeyError(f"Questão não encontrada: {questao_id}") from error

    def __iter__(self):
        return iter(self.questoes)

    def __len__(self) -> int:
        return len(self.questoes)


def carregar_catalogo(diretorio: str | Path = "data") -> CatalogoQuestoes:
    data_dir = Path(diretorio)
    if not data_dir.exists():
        raise FileNotFoundError(f"Diretório de questões não encontrado: {data_dir}")

    questions: list[Questao] = []
    for path in sorted(data_dir.glob("*.json")):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ErroCatalogo(f"Não foi possível ler {path}: {error}") from error
        if not isinstance(document, dict) or not isinstance(document.get("questoes"), list):
            continue
        if not document["questoes"]:
            continue
        for raw in document["questoes"]:
            if not isinstance(raw, dict):
                raise ErroCatalogo(f"Registro de questão inválido em {path}.")
            category = raw.get("categoria") or {}
            category_id = raw.get("disciplina_id", category.get("qsc_id"))
            try:
                category_id = int(category_id)
            except (TypeError, ValueError):
                continue
            if category_id not in CATEGORIAS:
                continue
            questions.append(normalizar_questao(raw, document, path.name))
    return CatalogoQuestoes(questions)
