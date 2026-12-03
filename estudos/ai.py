from __future__ import annotations

from typing import Protocol

from .models import Diagnostico, Tentativa


class ProvedorDiagnostico(Protocol):
    """Seam para provedores futuros; nenhuma chamada de IA é feita nesta versão."""

    def analisar(self, tentativa: Tentativa, evidencias: str) -> Diagnostico:
        """Retorna um diagnóstico validado sem substituir a confirmação do estudante."""
        ...


class ImportadorManual:
    """Importa diagnósticos gerados manualmente na interface do ChatGPT."""

    def importar(self, diretorio_dados: str, conteudo_json: str, tentativa_id: str) -> Diagnostico:
        from .historico import importar_diagnostico

        return importar_diagnostico(diretorio_dados, conteudo_json, tentativa_id)
