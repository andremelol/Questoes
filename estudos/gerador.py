from __future__ import annotations

import random
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from uuid import uuid4

from .catalogo import CatalogoQuestoes
from .html import renderizar_html
from .models import (
    FaixaDificuldade,
    ManifestoProva,
    Questao,
    QuestaoNaProva,
    SelecaoProva,
)
from .persistencia import gravar_json_atomico


class QuestoesInsuficientes(ValueError):
    def __init__(self, problemas: dict[str, dict[str, int]]):
        self.problemas = problemas
        detalhe = "; ".join(
            f"{disciplina}: solicitadas {info['solicitadas']}, "
            f"disponíveis {info['disponiveis']}"
            for disciplina, info in problemas.items()
        )
        super().__init__(f"Questões insuficientes para os filtros: {detalhe}")


def _topic_key(question: Questao) -> str:
    if question.topicos:
        return " > ".join(topic.nome for topic in question.topicos)
    return "sem classificação de tópico"


def _matches_topics(question: Questao, requested: list[str] | None) -> bool:
    if not requested:
        return True
    available = {topic.nome.casefold() for topic in question.topicos}
    return any(topic.casefold() in available for topic in requested)


def _source_band(question: Questao, mapping: dict[str, FaixaDificuldade]) -> FaixaDificuldade | None:
    if question.dificuldade_fonte is None:
        return None
    return mapping.get(str(question.dificuldade_fonte))


def _filter_candidates(
    questions: Iterable[Questao],
    discipline: str,
    selection: SelecaoProva,
    used_ids: set[str],
    used_fingerprints: set[str],
) -> list[Questao]:
    requested_topics = selection.topicos.get(discipline)
    requested_difficulty = selection.dificuldade.get(discipline, "aleatorio").casefold()
    valid_difficulties = {item.value for item in FaixaDificuldade}
    if requested_difficulty not in valid_difficulties | {"misto", "aleatorio", "qualquer"}:
        raise ValueError(f"Dificuldade não reconhecida para {discipline}: {requested_difficulty}")
    if requested_difficulty in valid_difficulties and not selection.dificuldade_fonte_map:
        raise ValueError(
            f"A faixa '{requested_difficulty}' de {discipline} não pode ser filtrada: "
            "configure um mapeamento validado em dificuldade_fonte_map."
        )
    requested_years = selection.anos_por_disciplina.get(discipline)
    requested_phases = selection.fases_por_disciplina.get(discipline)
    requested_types = selection.tipos_por_disciplina.get(discipline)

    candidates = []
    seen_fingerprints: set[str] = set()
    for question in questions:
        if question.disciplina is None or question.disciplina.casefold() != discipline.casefold():
            continue
        if selection.excluir_questoes_usadas and question.questao_id in used_ids:
            continue
        if question.fingerprint:
            if question.fingerprint in seen_fingerprints:
                continue
            if selection.excluir_questoes_usadas and question.fingerprint in used_fingerprints:
                continue
        if selection.instituicoes_pesos and question.instituicao not in selection.instituicoes_pesos:
            continue
        if requested_years and question.ano not in requested_years:
            continue
        if requested_phases and question.fase not in requested_phases:
            continue
        if requested_types and question.tipo not in requested_types:
            continue
        if not _matches_topics(question, requested_topics):
            continue
        if requested_difficulty in valid_difficulties:
            band = _source_band(question, selection.dificuldade_fonte_map)
            if band is None:
                continue
            if band.value != requested_difficulty:
                continue
        candidates.append(question)
        if question.fingerprint:
            seen_fingerprints.add(question.fingerprint)
    return candidates


def _weighted_institution_choice(
    institutions: Iterable[str],
    weights: dict[str, float],
    rng: random.Random,
) -> str:
    weight_by_institution = {
        institution: weights.get(institution, 1.0) for institution in institutions
    }
    total = sum(weight_by_institution.values())
    target = rng.random() * total
    selected_institution = next(iter(weight_by_institution))
    for institution, weight in weight_by_institution.items():
        target -= weight
        if target <= 0:
            selected_institution = institution
            break
    return selected_institution


def _distribute(
    candidates: list[Questao],
    quantity: int,
    weights: dict[str, float],
    difficulty_mode: str,
    rng: random.Random,
) -> list[Questao]:
    groups: dict[str, dict[tuple[str, str], list[Questao]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for question in candidates:
        difficulty_label = (
            str(question.dificuldade_fonte)
            if difficulty_mode == "misto"
            else "any"
        )
        group_key = (_topic_key(question), difficulty_label)
        groups[question.instituicao][group_key].append(question)

    selected: list[Questao] = []
    group_counts: Counter[tuple[str, tuple[str, str]]] = Counter()
    while len(selected) < quantity:
        available_institutions = [
            institution
            for institution, institution_groups in groups.items()
            if any(institution_groups.values())
        ]
        if not available_institutions:
            break

        institution = _weighted_institution_choice(
            available_institutions, weights, rng
        )
        available_groups = [
            key for key, questions in groups[institution].items() if questions
        ]
        least_used = min(group_counts[(institution, key)] for key in available_groups)
        balanced_groups = [
            key
            for key in available_groups
            if group_counts[(institution, key)] == least_used
        ]
        group_key = rng.choice(balanced_groups)
        question = rng.choice(groups[institution][group_key])
        groups[institution][group_key].remove(question)
        group_counts[(institution, group_key)] += 1
        selected.append(question)
    return selected


def selecionar_questoes(
    catalog: CatalogoQuestoes,
    selecao: SelecaoProva,
    questoes_usadas: set[str] | None = None,
    fingerprints_usados: set[str] | None = None,
) -> list[Questao]:
    used_ids = questoes_usadas or set()
    used_fingerprints = fingerprints_usados or set()
    rng = random.Random(selecao.semente)
    selected: list[Questao] = []
    problems: dict[str, dict[str, int]] = {}

    for discipline, quantity in selecao.quantidade_por_disciplina.items():
        selected_fingerprints = {
            question.fingerprint for question in selected if question.fingerprint
        }
        candidates = _filter_candidates(
            catalog,
            discipline,
            selecao,
            used_ids,
            used_fingerprints | selected_fingerprints,
        )
        if len(candidates) < quantity:
            problems[discipline] = {"solicitadas": quantity, "disponiveis": len(candidates)}
            continue
        mode = selecao.dificuldade.get(discipline, "aleatorio").casefold()
        selected.extend(_distribute(
            candidates,
            quantity,
            selecao.instituicoes_pesos,
            mode,
            rng,
        ))

    if problems:
        raise QuestoesInsuficientes(problems)
    rng.shuffle(selected)
    ids = [question.questao_id for question in selected]
    if len(ids) != len(set(ids)):
        raise RuntimeError("Erro interno: o gerador selecionou uma questão repetida.")
    fingerprints = [question.fingerprint for question in selected if question.fingerprint]
    if len(fingerprints) != len(set(fingerprints)):
        raise RuntimeError("Erro interno: o gerador selecionou conteúdo repetido.")
    return selected


def gerar_prova(
    catalog: CatalogoQuestoes,
    selecao: SelecaoProva,
    diretorio_dados: str | Path = "data",
    renderizador=renderizar_html,
) -> ManifestoProva:
    from .persistencia import obter_fingerprints_usados, obter_ids_usados

    data_dir = Path(diretorio_dados)
    used = obter_ids_usados(data_dir) if selecao.excluir_questoes_usadas else set()
    used_fingerprints = (
        obter_fingerprints_usados(data_dir)
        if selecao.excluir_questoes_usadas
        else set()
    )
    selected = selecionar_questoes(catalog, selecao, used, used_fingerprints)

    timestamp = datetime.now(timezone.utc)
    exam_id = f"prova-{timestamp.strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}"
    exam_dir = data_dir / "provas_geradas" / exam_id
    exam_dir.mkdir(parents=True, exist_ok=False)
    html_path = exam_dir / "prova.html"

    ordered = list(selected)
    manifest = ManifestoProva(
        prova_id=exam_id,
        criada_em=timestamp,
        arquivo_html=str(html_path),
        selecao=selecao,
        questoes=[
            QuestaoNaProva(
                questao_id=question.questao_id,
                ordem_na_prova=index,
                id_fonte=question.id_fonte,
                fonte_arquivo=question.fonte_arquivo,
                fingerprint=question.fingerprint,
            )
            for index, question in enumerate(ordered, start=1)
        ],
        total=len(ordered),
        por_disciplina=dict(Counter(question.disciplina or "Sem disciplina" for question in ordered)),
    )

    html_path.parent.mkdir(parents=True, exist_ok=True)
    renderizador(ordered, manifest, html_path)
    gravar_json_atomico(exam_dir / "manifesto.json", manifest.model_dump(mode="json"))
    return manifest
