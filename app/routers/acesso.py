"""Gates de acesso compartilhados por TODOS os routers — JSON e UI (FASE 6)."""
from __future__ import annotations

from fastapi import Depends, Request, Response

from app.core.config import settings
from app.core.navegacao import LEITURA_AMPLA
from app.core.seguranca import COOKIE_SESSAO, Sessao, criar_token, ler_token


class RedirecionarLogin(Exception):
    """Sem sessão válida → o handler em main.py manda para /login (ou devolve 401)."""


class SemPermissao(Exception):
    """Autenticado, mas o perfil não alcança o recurso (HTTP 403)."""

    def __init__(self, mensagem: str = "Seu perfil não tem acesso a esta parte do sistema.") -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem


def gravar_sessao(resp: Response, sessao: Sessao, horas: int | None = None) -> None:
    """Põe o JWT assinado no cookie. `secure` só em produção (em dev não há HTTPS)."""
    resp.set_cookie(
        COOKIE_SESSAO,
        criar_token(sessao, horas),
        httponly=True,
        samesite="lax",
        secure=settings.em_producao,
        max_age=(horas or settings.SESSAO_HORAS) * 3600,
    )


def limpar_sessao(resp: Response) -> None:
    resp.delete_cookie(COOKIE_SESSAO)


def sessao_opcional(request: Request) -> Sessao | None:
    """Sessão do request, ou `None`. Não levanta — para /login, /ui/aguarde e o shell."""
    return ler_token(request.cookies.get(COOKIE_SESSAO))


def exigir_sessao(request: Request) -> Sessao:
    """Gate das rotas autenticadas."""
    sessao = sessao_opcional(request)
    if sessao is None:
        raise RedirecionarLogin()
    return sessao


def exigir_coordenacao(sessao: Sessao = Depends(exigir_sessao)) -> Sessao:
    """Só a comissão (coordenação/admin) escreve. Perfil de leitura → 403."""
    if not sessao.pode_editar:
        raise SemPermissao()
    return sessao


def exigir_leitura_ampla(sessao: Sessao = Depends(exigir_sessao)) -> Sessao:
    """Telas de OPERAÇÃO em leitura (painel, histórico): comissão + docente."""
    if sessao.perfil not in LEITURA_AMPLA:
        raise SemPermissao("Esta tela é da comissão de estágios e do corpo docente.")
    return sessao
