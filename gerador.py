
import subprocess
import json
import sys
import webbrowser
import msvcrt

from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import box
from rich.text import Text
from rich.align import Align

console = Console()


def gerar_prova(arquivo_selecao):
    comando = [
        sys.executable,
        "main.py",
        "generate",
        "--selection",
        str(arquivo_selecao)
    ]

    try:
        with console.status(
            "[bold cyan]Gerando prova...[/bold cyan]",
            spinner="dots"
        ):
            resultado = subprocess.run(
                comando,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=True,
                cwd=Path(__file__).resolve().parent
            )

        return json.loads(resultado.stdout)

    except subprocess.CalledProcessError as erro:
        console.print(
            Panel(
                erro.stderr or erro.stdout or "Erro desconhecido.",
                title="[bold red]ERRO NA GERAÇÃO[/bold red]",
                border_style="red"
            )
        )
        sys.exit(1)

    except json.JSONDecodeError:
        console.print(
            "[bold red]Erro: JSON inválido retornado pelo main.py.[/bold red]"
        )
        sys.exit(1)

    except FileNotFoundError:
        console.print(
            "[bold red]Arquivo main.py não encontrado.[/bold red]"
        )
        sys.exit(1)


def abrir_prova(arquivo_html):
    diretorio = Path(__file__).resolve().parent
    caminho = diretorio / arquivo_html

    # Resolve o caminho absoluto do HTML
    caminho = caminho.resolve()

    console.print()

    console.print(
        Panel(
            "[bold bright_cyan]SUA PROVA ESTÁ PRONTA![/bold bright_cyan]\n\n"
            f"[bold white]{caminho}[/bold white]\n\n"
            "[bold green]ENTER[/bold green]  Abrir prova no navegador\n"
            "[bold red]ESC[/bold red]     Encerrar programa",
            title="[bold yellow]VISUALIZAR SIMULADO[/bold yellow]",
            border_style="bright_cyan",
            box=box.DOUBLE
        )
    )

    console.print(
        "[bold cyan]Aguardando comando...[/bold cyan]",
        end=""
    )

    while True:
        tecla = msvcrt.getch()

        # ENTER: abrir no navegador
        if tecla in (b"\r", b"\n"):

            console.print(
                "\n[bold green]Abrindo prova no navegador...[/bold green]"
            )

            if caminho.exists():
                webbrowser.open(caminho.as_uri())

                console.print(
                    "[bold green]Prova aberta com sucesso![/bold green]"
                )
            else:
                console.print(
                    f"[bold red]Arquivo HTML não encontrado: {caminho}[/bold red]"
                )

            break

        # ESC: encerrar
        elif tecla == b"\x1b":

            console.print(
                "\n[bold yellow]Programa encerrado.[/bold yellow]"
            )

            break


def exibir_resultado(dados):

    console.clear()

    # CABEÇALHO
    cabecalho = Text()
    cabecalho.append(
        "GERADOR DE SIMULADOS\n",
        style="bold bright_cyan"
    )
    cabecalho.append(
        "Sistema de geração e seleção de questões",
        style="dim white"
    )

    console.print()

    console.print(
        Panel(
            Align.center(cabecalho),
            border_style="bright_cyan",
            box=box.DOUBLE
        )
    )

    # INFORMAÇÕES GERAIS
    info = Table(
        title="INFORMAÇÕES DA PROVA",
        box=box.ROUNDED,
        border_style="cyan",
        header_style="bold cyan",
        expand=True
    )

    info.add_column("Propriedade", style="white")
    info.add_column("Valor", style="bold bright_white")

    info.add_row("Prova ID", dados.get("prova_id", "-"))

    info.add_row(
        "Status",
        "[bold green]GERADA COM SUCESSO[/bold green]"
        if dados.get("status") == "gerada"
        else str(dados.get("status", "-"))
    )

    info.add_row("Data de criação", dados.get("criada_em", "-"))
    info.add_row("Total de questões", str(dados.get("total", 0)))

    console.print(info)

    # DISTRIBUIÇÃO POR DISCIPLINA
    disciplinas = dados.get("por_disciplina", {})

    tabela = Table(
        title="DISTRIBUIÇÃO POR DISCIPLINA",
        box=box.ROUNDED,
        border_style="bright_blue",
        header_style="bold bright_blue",
        expand=True
    )

    tabela.add_column("Disciplina", style="bold white")
    tabela.add_column("Questões", justify="center", style="cyan")
    tabela.add_column("Distribuição", style="green")
    tabela.add_column("Percentual", justify="right", style="yellow")

    total = dados.get("total", 0)

    for disciplina, quantidade in disciplinas.items():

        percentual = quantidade / total * 100 if total else 0
        barra = "█" * quantidade

        tabela.add_row(
            disciplina,
            str(quantidade),
            f"[green]{barra}[/green]",
            f"{percentual:.1f}%"
        )

    console.print(tabela)

    # CONFIGURAÇÕES DA SELEÇÃO
    selecao = dados.get("selecao", {})

    config = Table(
        title="CONFIGURAÇÕES DA SELEÇÃO",
        box=box.ROUNDED,
        border_style="magenta",
        header_style="bold magenta",
        expand=True
    )

    config.add_column("Disciplina", style="white")
    config.add_column("Quantidade", justify="center", style="cyan")
    config.add_column("Dificuldade", justify="center", style="yellow")

    quantidades = selecao.get("quantidade_por_disciplina", {})
    dificuldades = selecao.get("dificuldade", {})

    for disciplina, quantidade in quantidades.items():

        config.add_row(
            disciplina,
            str(quantidade),
            dificuldades.get(disciplina, "-")
        )

    console.print(config)

    # INSTITUIÇÕES E PESOS
    instituicoes = selecao.get("instituicoes_pesos", {})

    tabela_inst = Table(
        title="INSTITUIÇÕES E PESOS",
        box=box.ROUNDED,
        border_style="yellow",
        header_style="bold yellow",
        expand=True
    )

    tabela_inst.add_column("Instituição", style="white")
    tabela_inst.add_column(
        "Peso",
        justify="center",
        style="bold yellow"
    )

    for instituicao, peso in instituicoes.items():
        tabela_inst.add_row(instituicao, str(peso))

    console.print(tabela_inst)

    # ARQUIVO HTML GERADO
    arquivo = dados.get("arquivo_html", "-")

    console.print(
        Panel(
            f"[bold green]{arquivo}[/bold green]",
            title="[bold cyan]ARQUIVO HTML GERADO[/bold cyan]",
            border_style="green",
            box=box.ROUNDED
        )
    )

    # RESUMO FINAL
    resumo = Text()

    resumo.append(
        "PROVA GERADA COM SUCESSO!\n",
        style="bold bright_green"
    )

    resumo.append(
        f"\nTotal de questões: {total}",
        style="bold white"
    )

    resumo.append(
        f"\nDisciplinas: {len(disciplinas)}",
        style="white"
    )

    resumo.append(
        f"\nInstituições: {len(instituicoes)}",
        style="white"
    )

    console.print(
        Panel(
            Align.center(resumo),
            border_style="bright_green",
            box=box.DOUBLE
        )
    )

    # ABRIR HTML OU ENCERRAR
    if arquivo != "-":
        abrir_prova(arquivo)

    console.print()


def main():

    diretorio = Path(__file__).resolve().parent

    arquivo_selecao = (
        diretorio / "selections" / "modeloO_FMQ.json"
    )

    # Permite informar outro arquivo pela linha de comando
    if len(sys.argv) > 1:
        arquivo_selecao = Path(sys.argv[1])

    if not arquivo_selecao.is_absolute():
        arquivo_selecao = diretorio / arquivo_selecao

    if not arquivo_selecao.exists():

        console.print(
            f"[bold red]Arquivo não encontrado:[/bold red] {arquivo_selecao}"
        )

        sys.exit(1)

    console.print(
        f"\n[dim]Seleção: {arquivo_selecao}[/dim]\n"
    )

    dados = gerar_prova(arquivo_selecao)

    exibir_resultado(dados)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[bold yellow]Operação cancelada.[/bold yellow]")
        sys.exit(0)
