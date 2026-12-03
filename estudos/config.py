from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
SEED_PATH = PROJECT_ROOT / "dados" / "provas_conhecidas.json"
ENV_PATH = PROJECT_ROOT / ".env"
APP = "https://app.estuda.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)

# Instituições com página pública de provas. A ordem é a usada nos menus.
INSTITUICOES: dict[str, dict[str, object]] = {
    "ITA": {"id": 162, "slug": "ita"},
    "IME": {"id": 43, "slug": "ime"},
    "AFA": {"id": 129, "slug": "afa"},
    "Escola Naval": {"id": 261, "slug": "escola_naval"},
    "EsPCEx": {"id": 74, "slug": "espcex"},
    "EFOMM": {"id": 237, "slug": "efomm"},
    "FUVEST (USP)": {"id": 4, "slug": "fuvest__usp_"},
    "INSPER": {"id": 41, "slug": "insper"},
    "EEAR": {"id": 187, "slug": "eear"},
    "ESA": {"id": 253, "slug": "esa"},
    "UFPR": {"id": 6, "slug": "ufpr"},
    "UFRGS": {"id": 20, "slug": "ufrgs"},
}

DISCIPLINAS: dict[int, str] = {
    1: "História",
    2: "Português",
    3: "Matemática",
    4: "Química",
    5: "Geografia",
    6: "Biologia",
    7: "Inglês",
    9: "Espanhol",
    10: "Física",
    11: "Filosofia",
    12: "Literatura",
    236: "Sociologia",
    241: "Arte",
    10696: "Educação Física",
}

DIFICULDADES: dict[int, str] = {0: "facil", 1: "media", 2: "dificil"}
DIFICULDADES_ROTULO = {
    "facil": "fácil",
    "media": "médio",
    "dificil": "difícil",
    "misto": "misto",
}

_ALIAS_INSTITUICAO = {
    "fuvest": "FUVEST (USP)",
    "fuvestusp": "FUVEST (USP)",
    "usp": "FUVEST (USP)",
    "escola naval": "Escola Naval",
    "escolanaval": "Escola Naval",
    "en": "Escola Naval",
    "espcex": "EsPCEx",
    "espc": "EsPCEx",
    "insper": "INSPER",
    "eear": "EEAR",
    "esa": "ESA",
    "afa": "AFA",
    "ime": "IME",
    "ita": "ITA",
    "efomm": "EFOMM",
    "ufpr": "UFPR",
    "ufrgs": "UFRGS",
}

_ALIAS_DISCIPLINA = {
    "historia": "História",
    "his": "História",
    "portugues": "Português",
    "port": "Português",
    "matematica": "Matemática",
    "mat": "Matemática",
    "quimica": "Química",
    "qui": "Química",
    "geografia": "Geografia",
    "geo": "Geografia",
    "biologia": "Biologia",
    "bio": "Biologia",
    "ingles": "Inglês",
    "ing": "Inglês",
    "espanhol": "Espanhol",
    "esp": "Espanhol",
    "fisica": "Física",
    "fis": "Física",
    "filosofia": "Filosofia",
    "fil": "Filosofia",
    "literatura": "Literatura",
    "lit": "Literatura",
    "sociologia": "Sociologia",
    "soc": "Sociologia",
    "arte": "Arte",
    "art": "Arte",
    "educacao fisica": "Educação Física",
    "ed fisica": "Educação Física",
    "edfisica": "Educação Física",
}


def slug(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", texto).strip("-").lower()


def _chave(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", texto).strip().casefold()


def normalizar_nome_instituicao(nome: str) -> str:
    chave = _chave(nome)
    if chave in _ALIAS_INSTITUICAO:
        return _ALIAS_INSTITUICAO[chave]
    for oficial in INSTITUICOES:
        if chave in {_chave(oficial), _chave(slug(oficial))}:
            return oficial
    return nome.strip()


def normalizar_disciplina(nome: str) -> str | None:
    chave = _chave(nome)
    if chave in _ALIAS_DISCIPLINA:
        return _ALIAS_DISCIPLINA[chave]
    for oficial in DISCIPLINAS.values():
        if chave == _chave(oficial):
            return oficial
    return None


def normalizar_dificuldade(valor: str | int | None) -> str:
    if valor is None:
        return "misto"
    texto = _chave(str(valor))
    mapa = {
        "facil": "facil",
        "fácil": "facil",
        "medio": "media",
        "médio": "media",
        "media": "media",
        "média": "media",
        "dificil": "dificil",
        "difícil": "dificil",
        "misto": "misto",
        "aleatorio": "misto",
        "qualquer": "misto",
        "0": "facil",
        "1": "media",
        "2": "dificil",
    }
    return mapa.get(texto, "misto")


def carregar_env(caminho: str | Path | None = None) -> dict[str, str]:
    """Lê o .env sem depender de bibliotecas externas."""
    path = Path(caminho) if caminho is not None else ENV_PATH
    dados: dict[str, str] = {}
    if not path.is_file():
        return dados
    for linha in path.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        chave = chave.strip()
        valor = valor.strip().strip("'\"")
        if chave:
            dados[chave] = valor
    return dados


def obter_env(nome: str, padrao: str | None = None) -> str | None:
    valor = os.environ.get(nome)
    if valor:
        return valor
    return carregar_env().get(nome, padrao)


def token_estuda() -> str | None:
    token = obter_env("ESTUDA_TOKEN")
    if not token or len(token) < 40:
        return None
    return token
