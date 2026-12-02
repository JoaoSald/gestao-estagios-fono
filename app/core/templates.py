"""Instância única de Jinja2Templates, compartilhada por main.py e pelos routers UI (FASE 5)."""
from __future__ import annotations

from fastapi.templating import Jinja2Templates
from starlette.requests import Request

from app.core.config import BASE_DIR
from app.core.navegacao import menu_de
from app.core.rotulos import rotulo
from app.core.seguranca import COOKIE_SESSAO, ler_token

TEMPLATES_DIR = BASE_DIR / "app" / "templates"
STATIC_DIR = BASE_DIR / "app" / "static"


def _contexto_usuario(request: Request) -> dict:
    """Injeta `usuario`/`pode_editar` em TODO render, inclusive nas parciais HTMX."""
    sessao = ler_token(request.cookies.get(COOKIE_SESSAO))
    return {"usuario": sessao, "pode_editar": bool(sessao and sessao.pode_editar)}


templates = Jinja2Templates(directory=str(TEMPLATES_DIR), context_processors=[_contexto_usuario])

templates.env.globals["menu_de"] = menu_de

templates.env.filters["rot"] = rotulo
templates.env.globals["rot"] = rotulo


def estatico(caminho: str) -> str:
    """URL de um arquivo estático com CACHE-BUST pela data de modificação."""
    arq = STATIC_DIR / caminho
    try:
        versao = int(arq.stat().st_mtime)
    except OSError:
        return f"/static/{caminho}"
    return f"/static/{caminho}?v={versao}"


templates.env.globals["estatico"] = estatico
