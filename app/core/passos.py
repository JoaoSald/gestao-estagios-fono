"""Ordem canônica dos passos do bootstrap — fonte única de verdade."""
from __future__ import annotations

PASSOS: list[tuple[str, str]] = [
    ("ciclo", "Ciclo"),
    ("docentes", "Docentes"),
    ("preceptores", "Preceptores"),
    ("eventos", "Eventos"),
    ("afastamentos", "Afastamentos"),
    ("oferta", "Áreas e Locais"),
    ("campo", "Config. de campo"),
    ("alunos", "Alunos"),
    ("montagem", "Montagem de prioridade"),
    ("revisao", "Revisão & Geração"),
]

TOTAL_PASSOS = len(PASSOS)

CHAVE_POR_NUMERO: dict[int, str] = {i: k for i, (k, _) in enumerate(PASSOS, start=1)}
NUMERO_POR_CHAVE: dict[str, int] = {k: i for i, k in CHAVE_POR_NUMERO.items()}

ROTULOS: list[str] = [rot for _k, rot in PASSOS]


def chave(passo: int) -> str:
    """Chave do passo, com clamp — `passo_bootstrap` fora da faixa cai no 1º/último."""
    return CHAVE_POR_NUMERO[max(1, min(TOTAL_PASSOS, passo))]


def numero(chave_passo: str) -> int:
    return NUMERO_POR_CHAVE[chave_passo]
