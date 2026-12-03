"""Executor para baixar provas completas da Estuda.com.

Uso:
    python baixador.py [ID_PROVA1] [ID_PROVA2] ...

Ou chame a função baixar_lista() a partir de outro script:

    from baixador import baixar_lista
    baixar_lista([422, 3337, 12345])
"""

from __future__ import annotations

import sys
from typing import Iterable

from api import baixar_prova_completa
from database import Database


def baixar_uma(prova_id: int, db: Database) -> dict:
    """Baixa uma única prova e salva no banco. Retorna resumo."""
    print(f"\n=== Baixando prova {prova_id} ===")
    dados = baixar_prova_completa(prova_id)

    db.salvar_prova(
        prova_id=dados["prova_id"],
        titulo=dados.get("titulo"),
        total_questoes=dados.get("total_questoes"),
    )

    for q in dados["questoes"]:
        db.salvar_questao(
            qst_id=q["qst_id"],
            prova_id=dados["prova_id"],
            enunciado=q.get("enunciado"),
            tipo=q.get("tipo"),
            dificuldade=q.get("dificuldade"),
            categoria_id=q.get("categoria_id"),
            resposta=q.get("resposta"),
        )

    resumo = {
        "prova_id": dados["prova_id"],
        "titulo": dados.get("titulo"),
        "total_questoes": len(dados["questoes"]),
    }
    print(
        f"  -> {resumo['total_questoes']} questão(ões) salva(s)"
        + (f" | Título: {resumo['titulo']}" if resumo["titulo"] else "")
    )
    return resumo


def baixar_lista(prova_ids: Iterable[int]) -> list[dict]:
    """Baixa uma lista de provas e salva todas no banco de dados."""
    db = Database()
    resultados: list[dict] = []

    try:
        for prova_id in prova_ids:
            try:
                resultado = baixar_uma(int(prova_id), db)
                resultados.append(resultado)
            except Exception as exc:  # noqa: BLE001
                print(f"  ERRO na prova {prova_id}: {exc}")
                resultados.append(
                    {"prova_id": int(prova_id), "erro": str(exc)}
                )
    finally:
        db.close()

    return resultados


def main(argv: list[str] | None = None) -> None:
    argv = argv if argv is not None else sys.argv[1:]

    if not argv:
        print("Uso: python baixador.py <ID_PROVA> [ID_PROVA2] ...")
        print("Exemplo: python baixador.py 422 3337")
        return

    ids = []
    for arg in argv:
        try:
            ids.append(int(arg))
        except ValueError:
            print(f"Ignorando valor inválido: {arg}")

    if not ids:
        print("Nenhum ID válido informado.")
        return

    print(f"Baixando {len(ids)} prova(s)...")
    resultados = baixar_lista(ids)

    print("\n=== RESUMO ===")
    total_questoes = 0
    for r in resultados:
        if "erro" in r:
            print(f"  Prova {r['prova_id']}: ERRO - {r['erro']}")
        else:
            total_questoes += r.get("total_questoes", 0)
            print(
                f"  Prova {r['prova_id']}: {r.get('total_questoes', 0)} questão(ões)"
                + (f" | {r.get('titulo')}" if r.get("titulo") else "")
            )
    print(f"\nTotal de questões baixadas: {total_questoes}")


if __name__ == "__main__":
    main()
