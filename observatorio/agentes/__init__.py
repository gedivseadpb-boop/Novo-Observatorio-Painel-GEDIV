"""Agentes de auditoria do Observatório GEDIV: código determinístico, sem IA e sem API paga.

Cada agente só LÊ a base (SQLite) e devolve duas coisas:
  - publico: contagens e códigos, que podem aparecer no registro público do GitHub;
  - privado: casos para conferência (IDs, páginas), que só vão para o Drive restrito.
Nenhum agente altera a base.
"""
from .consolidador import executar  # noqa: F401
