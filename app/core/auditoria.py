"""Mecanismo da trilha de auditoria — Nota Técnica 02/2026 (SETIC), item 7.4."""
from __future__ import annotations

import contextlib
import enum
import json
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any, Iterator

from sqlalchemy import event, func, insert, inspect, select
from sqlalchemy.orm import ORMExecuteState, Session

from app.core.logs import logger

_log = logger("auditoria")


class AcaoAuditoria:
    """Valores de `auditoria.acao` (texto, não ENUM do Postgres: incluir um tipo novo de evento não
    pode exigir migration).
    """

    INCLUSAO = "inclusao"
    ALTERACAO = "alteracao"
    EXCLUSAO = "exclusao"
    ALTERACAO_EM_LOTE = "alteracao_em_lote"
    EXCLUSAO_EM_LOTE = "exclusao_em_lote"
    LOGIN = "login"
    LOGIN_FALHA = "login_falha"
    LOGIN_BLOQUEADO = "login_bloqueado"
    LOGOUT = "logout"
    SCRIPT = "script"


def _modelo():
    """O model é importado sob demanda: `app.models` importa ESTE módulo para ligar os eventos,
    então importar o model no topo criaria um ciclo de import.
    """
    from app.models.auditoria import Auditoria
    return Auditoria

CAMPOS_OCULTOS = {"senha_hash"}
CAMPOS_IGNORADOS = {("usuarios", "ultimo_acesso")}
MAX_IDS_LOTE = 5000


@dataclass(frozen=True)
class Contexto:
    usuario_id: int | None = None
    usuario_email: str | None = None
    ip: str | None = None
    rota: str | None = None


_contexto: ContextVar[Contexto] = ContextVar("contexto_auditoria", default=Contexto())


def contexto_atual() -> Contexto:
    return _contexto.get()


def definir_contexto(ctx: Contexto):
    """Devolve o token para `restaurar_contexto` (padrão ContextVar)."""
    return _contexto.set(ctx)


def restaurar_contexto(token) -> None:
    _contexto.reset(token)


@contextlib.contextmanager
def contexto_script(nome_script: str, operador: str | None = None) -> Iterator[None]:
    """Identifica operações feitas por script de manutenção (fora do navegador)."""
    token = definir_contexto(Contexto(usuario_email=operador, rota=f"script:{nome_script}"))
    try:
        yield
    finally:
        restaurar_contexto(token)


def _valor(v: Any) -> Any:
    """Valor de coluna → algo que o JSONB aceita."""
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, enum.Enum):
        return v.value
    if isinstance(v, (datetime, date, time)):
        return v.isoformat()
    if isinstance(v, (Decimal, timedelta)):
        return str(v)
    if isinstance(v, (dict, list)):
        return json.loads(json.dumps(v, default=str))
    return str(v)


def _pk_texto(obj) -> str | None:
    estado = inspect(obj)
    ident = estado.mapper.primary_key_from_instance(obj)
    if not ident or all(i is None for i in ident):
        return None
    return ident[0] if len(ident) == 1 else ",".join(str(i) for i in ident)


def _colunas(obj):
    return inspect(obj).mapper.column_attrs


def _snapshot(obj) -> dict:
    """Valores JÁ carregados do objeto (não dispara SELECT durante o flush)."""
    carregado = inspect(obj).dict
    saida = {}
    for attr in _colunas(obj):
        if attr.key not in carregado:
            continue
        saida[attr.key] = "***" if attr.key in CAMPOS_OCULTOS else _valor(carregado[attr.key])
    return saida


def _diferencas(obj) -> dict:
    """{campo: [antes, depois]} só do que mudou neste flush."""
    estado = inspect(obj)
    tabela = estado.mapper.local_table.name
    saida = {}
    for attr in _colunas(obj):
        if (tabela, attr.key) in CAMPOS_IGNORADOS:
            continue
        hist = estado.attrs[attr.key].history
        if not hist.has_changes():
            continue
        antes = hist.deleted[0] if hist.deleted else None
        depois = hist.added[0] if hist.added else None
        if attr.key in CAMPOS_OCULTOS:
            saida[attr.key] = ["***", "***"]
        else:
            saida[attr.key] = [_valor(antes), _valor(depois)]
    return saida


def _linha(acao: str, entidade: str | None = None, registro_id: str | None = None,
           dados: dict | None = None, ctx: Contexto | None = None,
           usuario_id: int | None = None, usuario_email: str | None = None) -> dict:
    ctx = ctx or contexto_atual()
    return {
        "usuario_id": usuario_id if usuario_id is not None else ctx.usuario_id,
        "usuario_email": usuario_email if usuario_email is not None else ctx.usuario_email,
        "acao": acao,
        "entidade": entidade,
        "registro_id": registro_id,
        "dados": dados,
        "ip": ctx.ip,
        "rota": (ctx.rota or "")[:255] or None,
    }


def _gravar(session: Session, linhas: list[dict]) -> None:
    if not linhas:
        return
    session.connection().execute(insert(_modelo().__table__), linhas)
    for l in linhas:
        _log.info(
            "auditoria", extra={
                "evento": l["acao"], "entidade": l["entidade"], "registro_id": l["registro_id"],
                "usuario_id": l["usuario_id"], "usuario_email": l["usuario_email"],
                "ip": l["ip"], "rota": l["rota"],
            },
        )


def registrar(session: Session, acao: str, *, entidade: str | None = None,
              registro_id: str | int | None = None, dados: dict | None = None,
              usuario_id: int | None = None, usuario_email: str | None = None) -> None:
    """Grava um evento explícito (login, logout, script…) na transação corrente. Quem chama faz o commit."""
    _gravar(session, [_linha(
        acao, entidade, None if registro_id is None else str(registro_id), dados,
        usuario_id=usuario_id, usuario_email=usuario_email,
    )])


def _apos_flush(session: Session, flush_context) -> None:
    Auditoria = _modelo()
    linhas: list[dict] = []
    for obj in session.new:
        if isinstance(obj, Auditoria):
            continue
        linhas.append(_linha(AcaoAuditoria.INCLUSAO, inspect(obj).mapper.local_table.name,
                             _pk_texto(obj), _snapshot(obj)))
    for obj in session.dirty:
        if isinstance(obj, Auditoria) or not session.is_modified(obj, include_collections=False):
            continue
        dif = _diferencas(obj)
        if dif:
            linhas.append(_linha(AcaoAuditoria.ALTERACAO, inspect(obj).mapper.local_table.name,
                                 _pk_texto(obj), dif))
    for obj in session.deleted:
        if isinstance(obj, Auditoria):
            continue
        linhas.append(_linha(AcaoAuditoria.EXCLUSAO, inspect(obj).mapper.local_table.name,
                             _pk_texto(obj), _snapshot(obj)))
    _gravar(session, linhas)


def _antes_de_lote(estado: ORMExecuteState) -> None:
    """UPDATE/DELETE em lote: lê os ids afetados ANTES de executar e registra."""
    if not (estado.is_update or estado.is_delete):
        return
    stmt = estado.statement
    tabela = getattr(stmt, "table", None)
    if tabela is None or getattr(tabela, "name", None) == "auditoria":
        return
    pks = list(tabela.primary_key.columns)
    consulta = select(*pks).select_from(tabela)
    if stmt.whereclause is not None:
        consulta = consulta.where(stmt.whereclause)
    conexao = estado.session.connection()
    ids = [r[0] if len(r) == 1 else ",".join(map(str, r))
           for r in conexao.execute(consulta, estado.parameters or {}).all()]
    if not ids:
        return
    dados: dict[str, Any] = {
        "quantidade": len(ids),
        "ids": [_valor(i) for i in ids[:MAX_IDS_LOTE]],
        "criterio": str(stmt.whereclause) if stmt.whereclause is not None else None,
    }
    if estado.is_update:
        dados["campos"] = sorted(str(getattr(c, "key", c)) for c in getattr(stmt, "_values", {}) or {})
    acao = AcaoAuditoria.ALTERACAO_EM_LOTE if estado.is_update else AcaoAuditoria.EXCLUSAO_EM_LOTE
    _gravar(estado.session, [_linha(acao, tabela.name, None, dados)])


_ativo = False


def ativar() -> None:
    """Liga os eventos (idempotente)."""
    global _ativo
    if _ativo:
        return
    event.listen(Session, "after_flush", _apos_flush)
    event.listen(Session, "do_orm_execute", _antes_de_lote)
    _ativo = True


def falhas_recentes_de_login(session: Session, email: str, minutos: int) -> int:
    """Falhas de login para o e-mail na janela — base do bloqueio por força bruta."""
    Auditoria = _modelo()
    desde = datetime.now(timezone.utc) - timedelta(minutes=minutos)
    return session.scalar(
        select(func.count()).select_from(Auditoria).where(
            Auditoria.acao == AcaoAuditoria.LOGIN_FALHA,
            Auditoria.usuario_email == (email or "").strip().lower(),
            Auditoria.quando >= desde,
        )
    ) or 0
