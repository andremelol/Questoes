from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from .catalogo import CatalogoQuestoes
from .historico import listar_diagnosticos, listar_tentativas
from .models import Resultado
from .revisoes import listar_revisoes

MINIMO_AMOSTRAS = 10


def intervalo_wilson(sucessos: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    if total == 0:
        return None
    proportion = sucessos / total
    denominator = 1 + z * z / total
    center = (proportion + z * z / (2 * total)) / denominator
    margin = (
        z
        * math.sqrt(proportion * (1 - proportion) / total + z * z / (4 * total * total))
        / denominator
    )
    return max(0.0, center - margin), min(1.0, center + margin)


def _difficulty_label(question: Any) -> str:
    if question.dificuldade_calibrada:
        return question.dificuldade_calibrada.value
    if question.dificuldade_fonte is not None:
        return f"fonte:{question.dificuldade_fonte} (não calibrada)"
    return "sem classificação"


def _summarize_group(items: list[tuple[Any, Any, dict[str, str]]]) -> dict[str, Any]:
    latest_by_question: dict[str, tuple[Any, Any, dict[str, str]]] = {}
    for item in sorted(items, key=lambda row: row[0].realizada_em):
        latest_by_question[item[0].questao_id] = item
    independent_observations = list(latest_by_question.values())
    evaluated = [
        attempt
        for attempt, _, _ in independent_observations
        if attempt.resultado in {Resultado.CORRETA, Resultado.INCORRETA}
    ]
    correct = sum(attempt.resultado == Resultado.CORRETA for attempt in evaluated)
    unique_questions = len(independent_observations)
    autonomous = sum(attempt.nivel_ajuda == 0 for attempt, _, _ in items)
    ci = intervalo_wilson(correct, len(evaluated))
    enough_data = len(evaluated) >= MINIMO_AMOSTRAS
    return {
        "tentativas": len(items),
        "questoes_distintas": unique_questions,
        "avaliadas_com_gabarito": len(evaluated),
        "acertos": correct,
        "taxa_acerto": correct / len(evaluated) if evaluated else None,
        "intervalo_95": list(ci) if ci else None,
        "autonomia": autonomous / len(items) if items else None,
        "tentativas_autonomas": autonomous,
        "evidencia": (
            "comparação disponível"
            if enough_data
            else f"evidência insuficiente (menos de {MINIMO_AMOSTRAS} questões distintas avaliadas)"
        ),
    }


def calcular_metricas(
    diretorio_dados: str | Path,
    catalogo: CatalogoQuestoes,
    filtros: dict[str, set[str]] | None = None,
) -> dict[str, Any]:
    filters = filtros or {}
    attempts = listar_tentativas(diretorio_dados)
    diagnoses = listar_diagnosticos(diretorio_dados)
    reviews = listar_revisoes(diretorio_dados)
    questions = {question.questao_id: question for question in catalogo}
    filtered_attempts = []
    for attempt in attempts:
        question = questions.get(attempt.questao_id)
        if question is None:
            continue
        dimensions = {
            "disciplina": question.disciplina or "Sem disciplina",
            "topico": " > ".join(topic.nome for topic in question.topicos) or "Sem tópico",
            "instituicao": question.instituicao,
            "dificuldade": _difficulty_label(question),
            "tipo": question.tipo,
            "tentativa": attempt.tipo_tentativa,
        }
        if any(value and dimensions[key] not in value for key, value in filters.items()):
            continue
        filtered_attempts.append((attempt, question, dimensions))

    groups: dict[tuple[str, ...], list[tuple[Any, Any, dict[str, str]]]] = defaultdict(list)
    group_fields = ("disciplina", "topico", "instituicao", "dificuldade", "tipo", "tentativa")
    for item in filtered_attempts:
        dimensions = item[2]
        for field in group_fields:
            groups[(field, dimensions[field])].append(item)

    rows = []
    for (field, label), items in sorted(groups.items()):
        rows.append(
            {
                "dimensao": field,
                "grupo": label,
                **_summarize_group(items),
            }
        )

    comparable_dimensions = ("disciplina", "dificuldade", "tipo", "tentativa")
    fair_groups: dict[tuple[str, ...], list[tuple[Any, Any, dict[str, str]]]] = defaultdict(list)
    institution_groups: dict[tuple[str, ...], list[tuple[Any, Any, dict[str, str]]]] = defaultdict(list)
    topic_groups: dict[tuple[str, ...], list[tuple[Any, Any, dict[str, str]]]] = defaultdict(list)
    for item in filtered_attempts:
        dimensions = item[2]
        fair_groups[tuple(dimensions[key] for key in comparable_dimensions)].append(item)
        institution_keys = ("instituicao",) + comparable_dimensions
        institution_groups[tuple(dimensions[key] for key in institution_keys)].append(item)
        topic_keys = ("topico", "dificuldade", "tipo", "tentativa")
        topic_groups[tuple(dimensions[key] for key in topic_keys)].append(item)

    def rows_for(groups, keys):
        return [
            {**dict(zip(keys, key)), **_summarize_group(items)}
            for key, items in sorted(groups.items())
        ]

    diagnosis_counts: Counter[tuple[str, str, str]] = Counter()
    for diagnosis in diagnoses:
        question = questions.get(diagnosis.questao_id)
        if question is None:
            continue
        for hypothesis in diagnosis.hipoteses:
            if hypothesis.tipo is None:
                continue
            confirmed = any(
                item.tipo == hypothesis.tipo and item.estado == "confirmado"
                for item in diagnosis.confirmacoes_estudante
            )
            status = "confirmado" if confirmed else "hipótese não confirmada"
            topic = " > ".join(topic.nome for topic in question.topicos) or "Sem tópico"
            diagnosis_counts[(question.disciplina or "Sem disciplina", topic, status + ":" + hypothesis.tipo.value)] += 1

    review_pending = [
        review
        for review in reviews
        if review.estado.value == "pendente"
    ]
    results = Counter(attempt.resultado.value for attempt, _, _ in filtered_attempts)
    autonomous = sum(attempt.nivel_ajuda == 0 for attempt, _, _ in filtered_attempts)
    help_levels = Counter(str(attempt.nivel_ajuda) for attempt, _, _ in filtered_attempts)
    attempt_by_id = {attempt.tentativa_id: attempt for attempt in attempts}
    review_attempts = [
        (attempt, question)
        for attempt, question, _ in filtered_attempts
        if attempt.tipo_tentativa == "revisao"
    ]
    retention_groups: dict[str, list[Any]] = defaultdict(list)
    variant_topic_evidence: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"questoes": set(), "sessoes": set()}
    )
    for attempt, question in review_attempts:
        origin = attempt_by_id.get(attempt.revisao_de_tentativa_id or "")
        is_variant = origin is not None and origin.questao_id != attempt.questao_id
        retention_groups["variante" if is_variant else "questao_original"].append(attempt)
        if (
            is_variant
            and attempt.nivel_ajuda == 0
            and attempt.resultado == Resultado.CORRETA
        ):
            topic = " > ".join(topic.nome for topic in question.topicos) or "Sem tópico"
            variant_topic_evidence[topic]["questoes"].add(attempt.questao_id)
            variant_topic_evidence[topic]["sessoes"].add(attempt.realizada_em.date().isoformat())

    def retention_summary(items):
        evaluated = [
            attempt
            for attempt in items
            if attempt.resultado in {Resultado.CORRETA, Resultado.INCORRETA}
        ]
        correct = sum(attempt.resultado == Resultado.CORRETA for attempt in evaluated)
        return {
            "tentativas": len(items),
            "avaliadas": len(evaluated),
            "acertos": correct,
            "taxa_acerto": correct / len(evaluated) if evaluated else None,
            "autonomas": sum(attempt.nivel_ajuda == 0 for attempt in items),
        }

    mastery_evidence = []
    for topic, evidence in sorted(variant_topic_evidence.items()):
        distinct_questions = len(evidence["questoes"])
        sessions = len(evidence["sessoes"])
        mastery_evidence.append({
            "topico": topic,
            "variantes_corretas_autonomas": distinct_questions,
            "sessoes_distintas": sessions,
            "estado": (
                "evidência inicial de transferência"
                if distinct_questions >= 3 and sessions >= 2
                else "evidência insuficiente"
            ),
        })

    return {
        "visao_geral": {
            "tentativas": len(filtered_attempts),
            "questoes_distintas": len({attempt.questao_id for attempt, _, _ in filtered_attempts}),
            "resultados": dict(results),
            "taxa_acerto": (
                sum(attempt.resultado == Resultado.CORRETA for attempt, _, _ in filtered_attempts)
                / sum(
                    attempt.resultado in {Resultado.CORRETA, Resultado.INCORRETA}
                    for attempt, _, _ in filtered_attempts
                )
                if any(
                    attempt.resultado in {Resultado.CORRETA, Resultado.INCORRETA}
                    for attempt, _, _ in filtered_attempts
                )
                else None
            ),
            "autonomas": autonomous,
            "com_ajuda": sum(attempt.nivel_ajuda > 0 for attempt, _, _ in filtered_attempts),
            "taxa_autonomia": autonomous / len(filtered_attempts) if filtered_attempts else None,
            "revisoes_pendentes": len(review_pending),
            "distribuicao_ajuda": dict(help_levels),
        },
        "grupos": rows,
        "comparacoes_justas": rows_for(fair_groups, comparable_dimensions),
        "comparacoes_instituicao": rows_for(
            institution_groups,
            ("instituicao",) + comparable_dimensions,
        ),
        "comparacoes_topico": rows_for(
            topic_groups,
            ("topico", "dificuldade", "tipo", "tentativa"),
        ),
        "dificuldades": [
            {
                "disciplina": discipline,
                "topico": topic,
                "status_tipo_bloqueio": status_type,
                "ocorrencias": count,
            }
            for (discipline, topic, status_type), count in sorted(diagnosis_counts.items())
        ],
        "retencao": {
            "por_tipo": {
                kind: retention_summary(items)
                for kind, items in retention_groups.items()
            },
            "transferencia_por_topico": mastery_evidence,
            "nota": "Revisão da questão original mede retenção daquela questão; variante mede evidência de transferência.",
        },
        "revisoes": {
            "pendentes": len(review_pending),
            "vencidas": sum(review.data_prevista < date.today() for review in review_pending),
            "concluidas": sum(review.estado.value == "concluida" for review in reviews),
        },
    }
