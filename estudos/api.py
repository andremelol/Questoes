from __future__ import annotations

import base64
import json
import os
import time
from typing import Any, Mapping

import requests

from .config import carregar_env

API_BASE = "https://estudante.estuda.com/api/estudante"
AUTH_BASE = "https://estudante.estuda.com/api/auth"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)


def _token_subject(token: str | None) -> str | None:
    if not token:
        return None
    try:
        encoded = token.split(".")[1]
        encoded += "=" * (-len(encoded) % 4)
        subject = json.loads(base64.urlsafe_b64decode(encoded)).get("sub")
    except (IndexError, TypeError, ValueError):
        return None
    return str(subject) if subject is not None else None


def _wait_seconds(response: requests.Response, attempt: int) -> int:
    retry_after = response.headers.get("retry-after")
    try:
        return min(120, max(1, int(retry_after))) if retry_after else min(
            120, 10 * 2**attempt
        )
    except ValueError:
        return min(120, 10 * 2**attempt)


class ClienteApiEstuda:
    def __init__(
        self,
        session: requests.Session | None = None,
        environment: Mapping[str, str] | None = None,
    ):
        self._session = session if session is not None else requests.Session()
        self._owns_session = session is None
        credentials = (
            dict(environment)
            if environment is not None
            else {**carregar_env(), **os.environ}
        )
        self._token = credentials.get("ESTUDA_TOKEN")
        self._usuario = (
            credentials.get("ESTUDA_USUARIO")
            or _token_subject(self._token)
        )
        self._senha = credentials.get("ESTUDA_SENHA")

    def close(self) -> None:
        if self._owns_session:
            self._session.close()

    def _headers(self, token: str | None = None) -> dict[str, str]:
        headers = {
            "accept": "application/json",
            "accept-language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
            "content-type": "application/json",
            "origin": "https://estudante.estuda.com",
            "referer": "https://estudante.estuda.com/questoes",
            "user-agent": USER_AGENT,
        }
        if token:
            headers["authorization"] = f"Bearer {token}"
        return headers

    def _guardar_token(self, payload: dict[str, Any]) -> None:
        if not isinstance(payload, dict):
            raise ValueError("A API de autenticação retornou uma resposta inválida.")
        data = payload.get("data")
        token = data.get("token") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token.strip():
            raise ValueError("A API de autenticação não retornou um token válido.")
        self._token = token
        if not self._usuario:
            self._usuario = _token_subject(token)

    def _refresh(self) -> bool:
        if not self._token:
            return False
        for attempt in range(4):
            response = self._session.post(
                f"{AUTH_BASE}/refresh",
                headers=self._headers(self._token),
                json={},
                timeout=30,
            )
            if response.status_code == 429:
                delay = _wait_seconds(response, attempt)
                response.close()
                time.sleep(delay)
                continue
            if response.status_code != 200:
                response.close()
                return False
            try:
                self._guardar_token(response.json())
            finally:
                response.close()
            return True
        return False

    def _login(self) -> None:
        if not self._senha:
            raise RuntimeError(
                "Configure ESTUDA_SENHA no ambiente ou no arquivo .env para autenticar."
            )
        if not self._usuario:
            raise RuntimeError(
                "Configure ESTUDA_USUARIO ou ESTUDA_TOKEN no ambiente ou no arquivo .env."
            )
        usuario: int | str = (
            int(self._usuario) if self._usuario.isdigit() else self._usuario
        )
        response = self._session.post(
            f"{AUTH_BASE}/login",
            headers=self._headers(),
            json={"usuario": usuario, "chave": self._senha},
            timeout=30,
        )
        if response.status_code != 200:
            status = response.status_code
            response.close()
            raise RuntimeError(f"Falha na autenticação da API Estuda.com (HTTP {status}).")
        try:
            self._guardar_token(response.json())
        finally:
            response.close()

    def _autenticar(self) -> None:
        if not self._token or not self._refresh():
            self._login()

    def request(self, method: str, url: str, **kwargs: Any) -> Any:
        self._autenticar()
        refreshed = False
        for attempt in range(7):
            response = getattr(self._session, method)(
                url,
                headers=self._headers(self._token),
                timeout=60,
                **kwargs,
            )
            if response.status_code == 429:
                delay = _wait_seconds(response, attempt)
                response.close()
                time.sleep(delay)
                continue
            if response.status_code in {401, 403} and not refreshed:
                response.close()
                self._autenticar()
                refreshed = True
                continue
            try:
                response.raise_for_status()
                return response.json()
            finally:
                response.close()
        raise RuntimeError(f"A API Estuda.com excedeu o limite de tentativas em {url}.")

    def get(self, endpoint: str, params: dict[str, Any] | None = None) -> Any:
        return self.request("get", f"{API_BASE}/{endpoint}", params=params)

    def post(self, endpoint: str, payload: dict[str, Any]) -> Any:
        return self.request("post", f"{API_BASE}/{endpoint}", json=payload)

    def instituicoes(self) -> Any:
        return self.get("instituicoes")

    def categorias(self) -> Any:
        return self.get("categorias")

    def anos(self, instituicao_id: int | str) -> Any:
        return self.get("provas/anos", {"instituicao[]": instituicao_id})

    def provas(self, instituicao_id: int | str, pagina: int = 1) -> Any:
        return self.get(
            "provas",
            {"instituicao[]": instituicao_id, "page": pagina, "per_page": 30},
        )
