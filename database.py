"""Armazenamento SQLite de provas e questões baixadas.

Tabelas:
- provas_baixadas: metadados de cada prova baixada
- questoes_baixadas: questões de cada prova (enunciado, gabarito, etc.)
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class Database:
    def __init__(self, db_path: str | Path | None = None):
        if db_path is None:
            db_path = Path(__file__).resolve().parent / "data" / "questoes.db"
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.create_tables()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def create_tables(self) -> None:
        conn = self.connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS provas_baixadas (
                    spr_id INTEGER PRIMARY KEY,
                    titulo TEXT,
                    total_questoes INTEGER,
                    baixado_em TEXT
                );

                CREATE TABLE IF NOT EXISTS questoes_baixadas (
                    qst_id INTEGER PRIMARY KEY,
                    spr_id INTEGER,
                    enunciado TEXT,
                    tipo INTEGER,
                    dificuldade INTEGER,
                    categoria_id INTEGER,
                    resposta TEXT,
                    baixado_em TEXT,
                    FOREIGN KEY (spr_id) REFERENCES provas_baixadas(spr_id)
                );

                CREATE INDEX IF NOT EXISTS idx_questoes_spr_id
                ON questoes_baixadas(spr_id);
                """
            )
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def salvar_prova(
        self,
        prova_id: int,
        titulo: str | None,
        total_questoes: int | None,
    ) -> None:
        agora = self._now()
        conn = self.connect()
        try:
            conn.execute(
                """
                INSERT INTO provas_baixadas
                    (spr_id, titulo, total_questoes, baixado_em)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(spr_id) DO UPDATE SET
                    titulo = excluded.titulo,
                    total_questoes = excluded.total_questoes,
                    baixado_em = excluded.baixado_em
                """,
                (prova_id, titulo, total_questoes, agora),
            )
            conn.commit()
        finally:
            conn.close()

    def salvar_questao(
        self,
        qst_id: int,
        prova_id: int,
        enunciado: str | None,
        tipo: int | None,
        dificuldade: int | None,
        categoria_id: int | None,
        resposta: str | None,
    ) -> None:
        agora = self._now()
        conn = self.connect()
        try:
            conn.execute(
                """
                INSERT INTO questoes_baixadas
                    (qst_id, spr_id, enunciado, tipo, dificuldade,
                     categoria_id, resposta, baixado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(qst_id) DO UPDATE SET
                    spr_id = excluded.spr_id,
                    enunciado = excluded.enunciado,
                    tipo = excluded.tipo,
                    dificuldade = excluded.dificuldade,
                    categoria_id = excluded.categoria_id,
                    resposta = excluded.resposta,
                    baixado_em = excluded.baixado_em
                """,
                (
                    qst_id,
                    prova_id,
                    enunciado,
                    tipo,
                    dificuldade,
                    categoria_id,
                    resposta,
                    agora,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def listar_provas(self) -> list[dict[str, Any]]:
        conn = self.connect()
        try:
            rows = conn.execute(
                "SELECT * FROM provas_baixadas ORDER BY spr_id"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def listar_questoes_da_prova(self, prova_id: int) -> list[dict[str, Any]]:
        conn = self.connect()
        try:
            rows = conn.execute(
                "SELECT * FROM questoes_baixadas WHERE spr_id = ? ORDER BY qst_id",
                (prova_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def limpar(self) -> None:
        conn = self.connect()
        try:
            conn.execute("DELETE FROM questoes_baixadas")
            conn.execute("DELETE FROM provas_baixadas")
            conn.commit()
        finally:
            conn.close()

    def close(self) -> None:
        return None
