"""Ponto de entrada da API (FastAPI)."""
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.core import auditoria
from app.core.config import BASE_DIR, settings
from app.core.errors import DomainError
from app.core.logs import configurar_logs, logger
from app.core.seguranca import COOKIE_SESSAO, ler_token
from app.routers import (
    afastamentos, alunos, areas, ciclos, docentes, escala, eventos,
    health, locais, preceptores,
)
from app.routers.ui import bootstrap as ui_bootstrap
from app.routers.ui import cadastros as ui_cadastros
from app.routers.ui import consulta as ui_consulta
from app.routers.ui import escala as ui_escala
from app.routers.ui import paginas as ui_paginas
from app.routers.acesso import RedirecionarLogin, SemPermissao
from app.routers.ui.deps import Redirecionar

configurar_logs()
_log_acesso = logger("acesso")

_DOCS = settings.expor_docs_api

app = FastAPI(
    title="Gestão de Estágios — Fonoaudiologia UFCSPA",
    version=__version__,
    description="API do planejador de escala de estágios (server-rendered, Jinja2 + HTMX).",
    docs_url="/docs" if _DOCS else None,
    redoc_url="/redoc" if _DOCS else None,
    openapi_url="/openapi.json" if _DOCS else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.APP_ENV == "dev" else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = BASE_DIR / "app" / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


ROTAS_LIVRES = ("/login", "/logout", "/health", "/static")


@app.middleware("http")
async def bloquear_escrita_de_leitor(request: Request, call_next):
    """Perfil de LEITURA não escreve, em nenhuma rota — nem nas que esquecerem o gate."""
    if request.method in ("GET", "HEAD", "OPTIONS") or request.url.path.startswith(ROTAS_LIVRES):
        return await call_next(request)
    sessao = ler_token(request.cookies.get(COOKIE_SESSAO))
    if sessao is not None and not sessao.pode_editar:
        return _resposta_sem_permissao(
            request, "Seu perfil é somente leitura: esta ação é da comissão de estágios."
        )
    return await call_next(request)


# 'unsafe-inline': templates ainda têm <script>/style inline (limitação conhecida, ver CONFORMIDADE_SETIC).
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])
CABECALHOS_SEGURANCA = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


@app.middleware("http")
async def cabecalhos_de_seguranca(request: Request, call_next):
    resposta = await call_next(request)
    for nome, valor in CABECALHOS_SEGURANCA.items():
        resposta.headers.setdefault(nome, valor)
    if not request.url.path.startswith("/static"):
        resposta.headers["Cache-Control"] = "no-store"
    if settings.em_producao:
        resposta.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return resposta


CAMINHOS_SEM_LOG = ("/static", "/health")


# Registrado por último = middleware mais externo: o contexto de auditoria vale para os demais.
@app.middleware("http")
async def contexto_da_requisicao(request: Request, call_next):
    """Item 7.4 da Nota Técnica: identifica usuário, data/hora, IP e rota de cada acesso."""
    sessao = ler_token(request.cookies.get(COOKIE_SESSAO))
    ip = request.client.host if request.client else None
    rota = f"{request.method} {request.url.path}"
    token = auditoria.definir_contexto(auditoria.Contexto(
        usuario_id=sessao.usuario_id if sessao else None,
        usuario_email=sessao.email if sessao else None,
        ip=ip,
        rota=rota,
    ))
    inicio = time.perf_counter()
    status = 500
    try:
        resposta = await call_next(request)
        status = resposta.status_code
        return resposta
    finally:
        auditoria.restaurar_contexto(token)
        if not request.url.path.startswith(CAMINHOS_SEM_LOG):
            _log_acesso.info("acesso", extra={
                "evento": "acesso",
                "usuario_id": sessao.usuario_id if sessao else None,
                "usuario_email": sessao.email if sessao else None,
                "perfil": sessao.perfil.value if sessao else None,
                "ip": ip,
                "metodo": request.method,
                "caminho": request.url.path,
                "status": status,
                "duracao_ms": round((time.perf_counter() - inicio) * 1000, 1),
            })


CAMINHOS_DE_TELA = ("/ui", "/login", "/logout")


def _e_tela(request: Request) -> bool:
    caminho = request.url.path
    return caminho == "/" or caminho.startswith(CAMINHOS_DE_TELA)


def _e_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request") == "true"


def _resposta_sem_permissao(request: Request, mensagem: str) -> Response:
    """403 na forma que cada cliente entende."""
    if _e_htmx(request):
        return Response(content=mensagem, status_code=403, headers={"HX-Reswap": "none"},
                        media_type="text/plain; charset=utf-8")
    if _e_tela(request):
        return HTMLResponse(status_code=403, content=(
            "<!doctype html><meta charset='utf-8'>"
            "<title>Sem permissão · Gestão de Estágios</title>"
            "<div style=\"font-family:system-ui;max-width:32rem;margin:20vh auto;text-align:center\">"
            f"<h1 style='font-size:1.2rem'>Sem permissão</h1><p>{mensagem}</p>"
            "<p><a href='/'>Voltar ao início</a></p></div>"
        ))
    return JSONResponse(status_code=403, content={"detail": mensagem})


@app.exception_handler(DomainError)
def _domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    """Regra de negócio violada → JSON pt-BR com o status certo (400/404/409)."""
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.mensagem})


@app.exception_handler(RedirecionarLogin)
def _redirecionar_login(request: Request, exc: RedirecionarLogin) -> Response:
    """Sem sessão. Navegação vai para /login; HTMX pede ao próprio htmx que navegue (senão o
    fragmento de login seria injetado dentro da página); API recebe 401.
    """
    if _e_htmx(request):
        return Response(status_code=401, headers={"HX-Redirect": "/login"})
    if _e_tela(request):
        return RedirectResponse("/login", status_code=303)
    return JSONResponse(status_code=401, content={"detail": "Autenticação necessária."})


@app.exception_handler(SemPermissao)
def _sem_permissao(request: Request, exc: SemPermissao) -> Response:
    """Logado, mas fora do alcance do perfil → 403 (nunca /login: quem já entrou acharia que a
    sessão caiu e tentaria de novo para sempre).
    """
    return _resposta_sem_permissao(request, exc.mensagem)


@app.exception_handler(Redirecionar)
def _redirecionar(request: Request, exc: Redirecionar) -> RedirectResponse:
    """Gate por estado do ciclo → welcome/bootstrap/painel/aguarde."""
    return RedirectResponse(exc.destino, status_code=303)


app.include_router(health.router)
app.include_router(areas.router)
app.include_router(docentes.router)
app.include_router(preceptores.router)
app.include_router(ciclos.router)
app.include_router(locais.router)
app.include_router(alunos.router)
app.include_router(afastamentos.router)
app.include_router(eventos.router)
app.include_router(escala.router)

app.include_router(ui_paginas.auth_router)
# consulta antes de cadastros: lá há padrões gulosos (/{recurso}/form, POST /{recurso}).
app.include_router(ui_consulta.router)
app.include_router(ui_consulta.router_amplo)
app.include_router(ui_consulta.router_livre)
app.include_router(ui_bootstrap.router)
app.include_router(ui_paginas.router)
app.include_router(ui_cadastros.router)
app.include_router(ui_escala.router)
