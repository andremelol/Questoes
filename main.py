from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from estudos.auditoria import auditar_catalogo
from estudos.baixar_provas import baixar_provas
from estudos.catalogo import carregar_catalogo
from estudos.config import INSTITUICOES
from estudos.fontes import normalizar_arquivos_locais
from estudos.gerador import gerar_prova
from estudos.historico import importar_diagnostico, registrar_tentativa
from estudos.latex import validar_jsons_latex
from estudos.models import SelecaoProva, Tentativa
from estudos.nomes_json import renomear_jsons
from estudos.reprocessamento import reprocessar_diretorio
from estudos.revisoes import agendar_revisao


def _read_json(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sistema local de estudos por questões.")
    commands = parser.add_subparsers(dest="command", required=True)

    audit = commands.add_parser("audit", help="Audita os arquivos JSON da base.")
    audit.add_argument("--data", default="data")
    audit.add_argument("--output", default="data/auditorias/auditoria_catalogo.json")
    audit.add_argument("--verify-remote-images", action="store_true")

    generate = commands.add_parser("generate", help="Gera uma prova em HTML.")
    generate.add_argument("--data", default="data")
    generate.add_argument("--selection", required=True, help="JSON de configuração da prova.")

    normalize = commands.add_parser(
        "normalize",
        help="Filtra as seis disciplinas permitidas e padroniza os vestibulares locais.",
    )
    normalize.add_argument("--data", default="data")

    download = commands.add_parser(
        "download",
        help="Baixa provas dos vestibulares configurados usando a API Estuda.com.",
    )
    download.add_argument("--data", default="data")
    download.add_argument(
        "--inst",
        choices=tuple(INSTITUICOES),
        help="Baixa só este vestibular configurado.",
    )
    download.add_argument("--force", action="store_true")

    rename_jsons = commands.add_parser(
        "rename-jsons",
        help="Padroniza os nomes dos JSONs de questões usando instituição, ano e fase.",
    )
    rename_jsons.add_argument("--data", default="data")
    rename_jsons.add_argument(
        "--apply",
        action="store_true",
        help="Executa as renomeações; sem esta opção, apenas mostra o plano.",
    )

    reprocess = commands.add_parser(
        "reprocess",
        help="Rebaixa e corrige os JSONs locais a partir das páginas públicas.",
    )
    reprocess.add_argument("--data", default="data")
    reprocess.add_argument("--backup")
    reprocess.add_argument("--dry-run", action="store_true")
    reprocess.add_argument("--resume", action="store_true")

    validate_latex = commands.add_parser(
        "validate-latex",
        help="Valida fórmulas e imagens LaTeX dos JSONs.",
    )
    validate_latex.add_argument("--data", default="data")
    validate_latex.add_argument(
        "--output",
        default="data/auditorias/latex_validation.json",
    )
    validate_latex.add_argument("--remote", action="store_true")

    attempt = commands.add_parser("record-attempt", help="Registra uma tentativa em JSON.")
    attempt.add_argument("--data", default="data")
    attempt.add_argument("--json", required=True, help="Arquivo JSON da tentativa.")

    diagnosis = commands.add_parser("import-diagnosis", help="Importa diagnóstico manual do ChatGPT.")
    diagnosis.add_argument("--data", default="data")
    diagnosis.add_argument("--attempt-id", required=True)
    diagnosis.add_argument("--json", required=True, help="Arquivo JSON do diagnóstico.")

    due = commands.add_parser("due-reviews", help="Lista revisões pendentes/vencidas.")
    due.add_argument("--data", default="data")
    return parser


def main() -> None:
    args = _build_parser().parse_args()
    if args.command == "audit":
        report = auditar_catalogo(args.data, args.verify_remote_images)
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Auditoria salva em {output}")
        print(f"Arquivos: {report['arquivos']['encontrados']}; questões: {report['questoes']}")
        print(f"IDs repetidos: {len(report['duplicatas_por_id'])}; conteúdo repetido: {len(report['duplicatas_por_conteudo'])}")
        return

    if args.command == "generate":
        selection = SelecaoProva.model_validate(_read_json(args.selection))
        catalog = carregar_catalogo(args.data)
        manifest = gerar_prova(catalog, selection, args.data)
        print(json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return

    if args.command == "normalize":
        normalizar_arquivos_locais(args.data)
        return

    if args.command == "download":
        report = baixar_provas(args.data, instituicao=args.inst, force=args.force)
        print(
            f"Instituições: {report['instituicoes']}; provas encontradas: "
            f"{report['provas_encontradas']}; baixadas: {report['baixadas']}; "
            f"já existentes: {report['existentes']}; sem questões permitidas: "
            f"{report['sem_questoes_permitidas']}."
        )
        return

    if args.command == "rename-jsons":
        report = renomear_jsons(args.data, aplicar=args.apply)
        for item in report["renomeacoes"]:
            status = "renomeado" if args.apply else "planejado"
            print(f"[{status}] {item['de']} -> {item['para']}")
        print(
            f"JSONs encontrados: {report['arquivos_encontrados']}; "
            f"renomeações: {report['renomeados'] if args.apply else len(report['renomeacoes'])}; "
            f"já padronizados: {report['ignorados']}; falhas: {len(report['falhas'])}."
        )
        if report["falhas"]:
            for failure in report["falhas"]:
                print(f"[erro] {failure['arquivo']}: {failure['erro']}")
            raise SystemExit(1)
        if not args.apply:
            print("Prévia apenas; use --apply para executar.")
        return

    if args.command == "reprocess":
        report = reprocessar_diretorio(
            args.data,
            dry_run=args.dry_run,
            diretorio_backup=args.backup,
            resume=args.resume,
        )
        print(
            f"Concluído: {report['reprocessados']}/{report['arquivos_encontrados']} "
            f"JSONs reprocessados; falhas: {len(report['falhas'])}."
        )
        if report["backup"]:
            print(f"Backups: {report['backup']}")
        if report["falhas"]:
            for failure in report["falhas"]:
                print(f"[erro] {failure['arquivo']}: {failure['erro']}")
            raise SystemExit(1)
        return

    if args.command == "validate-latex":
        report = validar_jsons_latex(
            args.data,
            verificar_remoto=args.remote,
        )
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(
            f"Fórmulas: {report['imagens_formula']} em "
            f"{report['urls_formula_unicas']} URLs; problemas: "
            f"{len(report['problemas_estruturais'])} estruturais, "
            f"{len(report['latex_textual_sem_renderizador'])} LaTeX textual, "
            f"{len(report['recursos_remotos_quebrados'])} recursos remotos."
        )
        print(f"Relatório salvo em {output}")
        if (
            report["arquivos_invalidos"]
            or report["problemas_estruturais"]
            or report["latex_textual_sem_renderizador"]
            or report["recursos_remotos_quebrados"]
        ):
            raise SystemExit(1)
        return

    if args.command == "record-attempt":
        raw = _read_json(args.json)
        raw.setdefault("tentativa_id", f"tent-{uuid4()}")
        raw.setdefault("realizada_em", datetime.now().astimezone().isoformat())
        attempt = Tentativa.model_validate(raw)
        path = registrar_tentativa(args.data, attempt)
        review = agendar_revisao(args.data, attempt)
        print(f"Tentativa salva em {path}")
        if review:
            print(f"Revisão agendada para {review.data_prevista} ({review.tipo.value})")
        return

    if args.command == "import-diagnosis":
        text = Path(args.json).read_text(encoding="utf-8")
        diagnosis = importar_diagnostico(args.data, text, args.attempt_id)
        print(f"Diagnóstico importado: {diagnosis.diagnostico_id}")
        return

    if args.command == "due-reviews":
        from estudos.revisoes import revisoes_pendentes

        print(json.dumps(
            [review.model_dump(mode="json") for review in revisoes_pendentes(args.data)],
            ensure_ascii=False,
            indent=2,
        ))


if __name__ == "__main__":
    main()
