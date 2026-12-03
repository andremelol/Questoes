from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st
from bs4 import BeautifulSoup

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from estudos.catalogo import carregar_catalogo
from estudos.historico import listar_diagnosticos, listar_tentativas
from estudos.metricas import MINIMO_AMOSTRAS, calcular_metricas

DATA_DIR = PROJECT_ROOT / "data"

st.set_page_config(page_title="Estudos por questões", layout="wide")
st.title("Acompanhamento de estudos")
st.caption("Desempenho, autonomia, domínio conceitual e retenção são dimensões separadas.")

try:
    catalog = carregar_catalogo(DATA_DIR)
    all_attempts = listar_tentativas(DATA_DIR)
    all_diagnoses = listar_diagnosticos(DATA_DIR)
except (OSError, ValueError) as error:
    st.error(f"Não foi possível carregar os dados: {error}")
    st.stop()

questions = {question.questao_id: question for question in catalog}
disciplines = sorted({q.disciplina or "Sem disciplina" for q in catalog})
institutions = sorted({q.instituicao for q in catalog})
topics = sorted({" > ".join(t.nome for t in q.topicos) for q in catalog if q.topicos})
difficulties = sorted({
    q.dificuldade_calibrada.value
    if q.dificuldade_calibrada
    else f"fonte:{q.dificuldade_fonte} (não calibrada)"
    if q.dificuldade_fonte is not None
    else "sem classificação"
    for q in catalog
})
question_types = sorted({q.tipo for q in catalog})
with st.sidebar:
    st.header("Filtros")
    discipline_filter = st.multiselect("Disciplina", disciplines)
    institution_filter = st.multiselect("Instituição", institutions)
    topic_filter = st.multiselect("Tópico", topics)
    difficulty_filter = st.multiselect("Dificuldade", difficulties)
    question_type_filter = st.multiselect("Tipo de questão", question_types)
    attempt_filter = st.multiselect("Tipo de tentativa", ["primeira", "revisao"])
    st.caption("Dificuldades da fonte permanecem sem calibração até serem mapeadas.")

filters = {
    "disciplina": set(discipline_filter),
    "instituicao": set(institution_filter),
    "topico": set(topic_filter),
    "dificuldade": set(difficulty_filter),
    "tipo": set(question_type_filter),
    "tentativa": set(attempt_filter),
}
try:
    summary = calcular_metricas(DATA_DIR, catalog, filters)
except (OSError, ValueError) as error:
    st.error(f"Erro ao calcular métricas: {error}")
    st.stop()

overview = summary["visao_geral"]
cols = st.columns(6)
cols[0].metric("Tentativas", overview["tentativas"])
cols[1].metric("Questões distintas", overview["questoes_distintas"])
cols[2].metric(
    "Acerto",
    f"{overview['taxa_acerto']:.0%}" if overview["taxa_acerto"] is not None else "—",
)
cols[3].metric(
    "Autonomia",
    f"{overview['taxa_autonomia']:.0%}" if overview["taxa_autonomia"] is not None else "—",
)
cols[4].metric("Com ajuda", overview["com_ajuda"])
cols[5].metric("Revisões pendentes", overview["revisoes_pendentes"])

st.subheader("As quatro dimensões")
dimension_tabs = st.tabs(["Desempenho", "Autonomia", "Domínio conceitual", "Retenção"])
with dimension_tabs[0]:
    st.write("Acerto usa apenas tentativas objetivas avaliadas. Discursivas e itens sem gabarito não entram no denominador.")
    st.json({
        "resultados": overview["resultados"],
        "taxa_acerto": overview["taxa_acerto"],
    })
with dimension_tabs[1]:
    st.write("Autonomia é nível de ajuda 0; a distribuição abaixo mantém cada nível visível.")
    st.json({
        "taxa_autonomia": overview["taxa_autonomia"],
        "distribuicao_ajuda": overview["distribuicao_ajuda"],
    })
with dimension_tabs[2]:
    st.write("As hipóteses de bloqueio vêm dos diagnósticos; transferência exige acerto autônomo em variantes.")
    if summary["dificuldades"]:
        st.dataframe(summary["dificuldades"], use_container_width=True, hide_index=True)
    if summary["retencao"]["transferencia_por_topico"]:
        st.dataframe(
            summary["retencao"]["transferencia_por_topico"],
            use_container_width=True,
            hide_index=True,
        )
with dimension_tabs[3]:
    st.write(summary["retencao"]["nota"])
    st.json(summary["retencao"]["por_tipo"])
    st.json(summary["revisoes"])

st.subheader("Comparações estratificadas")
rows = summary["grupos"]
if rows:
    st.dataframe(rows, use_container_width=True, hide_index=True)
    st.caption(
        f"Taxas com menos de {MINIMO_AMOSTRAS} questões distintas avaliadas são marcadas como evidência insuficiente. "
        "As tabelas abaixo controlam disciplina, dificuldade, tipo da questão e tentativa."
    )
    st.markdown("**Visão comparável por estratos**")
    st.dataframe(summary["comparacoes_justas"], use_container_width=True, hide_index=True)
    st.markdown("**Instituições nos mesmos estratos**")
    st.dataframe(summary["comparacoes_instituicao"], use_container_width=True, hide_index=True)
else:
    st.info("Ainda não há tentativas registradas para os filtros atuais.")

st.subheader("Mapa de dificuldades")
if summary["dificuldades"]:
    st.dataframe(summary["dificuldades"], use_container_width=True, hide_index=True)
else:
    st.info("Ainda não há diagnósticos importados.")

st.subheader("Histórico filtrável")
attempt_rows = []
for attempt in all_attempts:
    question = questions.get(attempt.questao_id)
    if question is None:
        continue
    if discipline_filter and (question.disciplina or "Sem disciplina") not in discipline_filter:
        continue
    if institution_filter and question.instituicao not in institution_filter:
        continue
    question_topic = " > ".join(topic.nome for topic in question.topicos)
    if topic_filter and question_topic not in topic_filter:
        continue
    question_difficulty = (
        question.dificuldade_calibrada.value
        if question.dificuldade_calibrada
        else f"fonte:{question.dificuldade_fonte} (não calibrada)"
        if question.dificuldade_fonte is not None
        else "sem classificação"
    )
    if difficulty_filter and question_difficulty not in difficulty_filter:
        continue
    if question_type_filter and question.tipo not in question_type_filter:
        continue
    attempt_rows.append({
        "data": attempt.realizada_em.isoformat(),
        "questao_id": attempt.questao_id,
        "instituicao": question.instituicao,
        "ano": question.ano,
        "fase": question.fase,
        "disciplina": question.disciplina,
        "topico": question_topic,
        "dificuldade_pessoal": attempt.dificuldade_pessoal,
        "nivel_ajuda": attempt.nivel_ajuda,
        "resultado": attempt.resultado.value,
        "tipo_tentativa": attempt.tipo_tentativa,
    })
st.dataframe(attempt_rows, use_container_width=True, hide_index=True)

question_id = st.text_input("Abrir questão pelo ID")
if question_id:
    question = questions.get(question_id)
    if question is None:
        st.warning("ID não encontrado no catálogo carregado.")
    else:
        st.markdown(f"### {question.instituicao} {question.ano} · {question.disciplina}")
        st.markdown(BeautifulSoup(question.texto_base_html or "", "html.parser").get_text(" ", strip=True))
        st.markdown(BeautifulSoup(question.enunciado_html, "html.parser").get_text(" ", strip=True))
        st.write([attempt.model_dump(mode="json") for attempt in all_attempts if attempt.questao_id == question_id])
        st.write([diagnosis.model_dump(mode="json") for diagnosis in all_diagnoses if diagnosis.questao_id == question_id])
