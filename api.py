"""Cliente para a Estuda.com usando apenas rotas públicas.

Não requer autenticação. Usa:
- GET https://app.estuda.com/questoes_imprimir/?prova=<id>&gabarito=1
- GET https://app.estuda.com/questoes   (para listar instituições e anos)
"""

from __future__ import annotations

import requests
from bs4 import BeautifulSoup

APP_BASE = "https://app.estuda.com"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/140.0.0.0 Safari/537.36"
)


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "pt-BR,pt;q=0.9"})
    return s


def listar_instituicoes() -> list[dict]:
    """Retorna lista de instituições/vestibulares disponíveis na página pública."""
    s = _session()
    resp = s.get(f"{APP_BASE}/questoes", timeout=60)
    resp.raise_for_status()
    resp.encoding = "iso-8859-1"

    soup = BeautifulSoup(resp.text, "html.parser")
    insts: list[dict] = []

    select = soup.find("select", {"name": "instituicao[]"}) or soup.find(
        "select", {"id": "instituicao[]"}
    )
    if select is None:
        # fallback: tenta qualquer select com options de instituição
        for sel in soup.find_all("select"):
            opts = sel.find_all("option")
            if any("instituicao" in (o.get("value") or "") for o in opts):
                select = sel
                break

    if select is None:
        return insts

    for opt in select.find_all("option"):
        valor = opt.get("value", "").strip()
        texto = opt.get_text(" ", strip=True)
        if not valor or not texto:
            continue
        if texto.lower() in ("nenhum selecionado", "selecione"):
            continue
        insts.append({"id": int(valor), "nome": texto})

    insts.sort(key=lambda x: x["nome"])
    return insts


def listar_anos(instituicao_id: int) -> list[int]:
    """Retorna anos disponíveis para uma instituição."""
    s = _session()
    resp = s.get(
        f"{APP_BASE}/questoes",
        params={"instituicao[]": instituicao_id},
        timeout=60,
    )
    resp.raise_for_status()
    resp.encoding = "iso-8859-1"

    soup = BeautifulSoup(resp.text, "html.parser")
    anos: set[int] = set()

    select = soup.find("select", {"name": "ano[]"}) or soup.find(
        "select", {"id": "ano[]"}
    )
    if select:
        for opt in select.find_all("option"):
            valor = opt.get("value", "").strip()
            if valor.isdigit():
                anos.add(int(valor))

    return sorted(anos)


def baixar_html_prova(prova_id: int, gabarito: bool = True) -> str:
    """Baixa o HTML da página de impressão de uma prova.

    Não requer login. Quando gabarito=True, inclui o bloco #gabarito.
    """
    s = _session()
    params = {"prova": prova_id}
    if gabarito:
        params["gabarito"] = 1

    resp = s.get(f"{APP_BASE}/questoes_imprimir/", params=params, timeout=120)
    resp.raise_for_status()
    return resp.content.decode("iso-8859-1", errors="replace")


def extrair_gabarito(html: str) -> dict[int, str | None]:
    """Extrai gabarito do HTML: {qst_id: letra | 'anulada' | None}."""
    soup = BeautifulSoup(html, "html.parser")
    gabarito: dict[int, str | None] = {}

    container = soup.find("div", id="gabarito")
    if not container:
        return gabarito

    for div in container.find_all("div", id=True):
        ident = str(div.get("id") or "")
        if not ident.isdigit():
            continue
        span = div.find("span", class_="float-right")
        if span is None:
            gabarito[int(ident)] = None
            continue
        texto = span.get_text(" ", strip=True).lower()
        if "anulada" in texto:
            gabarito[int(ident)] = "anulada"
        elif texto:
            gabarito[int(ident)] = texto
        else:
            gabarito[int(ident)] = None

    return gabarito


def extrair_questoes(html: str, gabarito: dict[int, str | None] | None = None) -> list[dict]:
    """Extrai todas as questões da página de impressão.

    Retorna lista de dicionários com:
      qst_id, enunciado, tipo, dificuldade, categoria_id, resposta
    """
    if gabarito is None:
        gabarito = {}

    soup = BeautifulSoup(html, "html.parser")
    questoes: list[dict] = []

    for elem in soup.find_all("div", id=True):
        ident = str(elem.get("id") or "")
        if not ident.startswith("d_questao_"):
            continue

        qst_id_str = ident.replace("d_questao_", "")
        if not qst_id_str.isdigit():
            continue
        qst_id = int(qst_id_str)

        # Enunciado
        pergunta = elem.find("div", class_="pergunta")
        enunciado = pergunta.get_text(" ", strip=True) if pergunta else ""

        # Tipo (atributo tipo: 1 objetiva, 2 discursiva)
        tipo = None
        tipo_attr = elem.get("tipo")
        if tipo_attr and str(tipo_attr).isdigit():
            tipo = int(tipo_attr)

        # Dificuldade (classe dificuldadeN)
        dificuldade = None
        for cls in elem.get("class", []):
            if cls.startswith("dificuldade"):
                try:
                    dificuldade = int(cls.replace("dificuldade", ""))
                except ValueError:
                    pass

        # Categoria (classe catN)
        categoria_id = None
        for cls in elem.get("class", []):
            if cls.startswith("cat"):
                try:
                    categoria_id = int(cls.replace("cat", ""))
                except ValueError:
                    pass

        questoes.append(
            {
                "qst_id": qst_id,
                "enunciado": enunciado,
                "tipo": tipo,
                "dificuldade": dificuldade,
                "categoria_id": categoria_id,
                "resposta": gabarito.get(qst_id),
            }
        )

    questoes.sort(key=lambda q: q["qst_id"])
    return questoes


def baixar_prova_completa(prova_id: int) -> dict:
    """Baixa uma prova completa (questões + gabarito) da rota pública.

    Retorna dicionário com metadados e lista de questões.
    """
    html = baixar_html_prova(prova_id, gabarito=True)
    gabarito = extrair_gabarito(html)
    questoes = extrair_questoes(html, gabarito)

    # Tenta extrair nome da prova do título da página
    soup = BeautifulSoup(html, "html.parser")
    titulo = ""
    h1 = soup.find("h1")
    if h1:
        titulo = h1.get_text(" ", strip=True)

    return {
        "prova_id": prova_id,
        "titulo": titulo,
        "total_questoes": len(questoes),
        "questoes": questoes,
        "html": html,
    }
