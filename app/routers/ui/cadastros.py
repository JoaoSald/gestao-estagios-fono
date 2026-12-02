"""Parciais HTMX de CRUD (alunos, docentes, preceptores, afastamentos, locais, eventos)."""
from __future__ import annotations

import json
import unicodedata
from datetime import date, time

from fastapi import APIRouter, Depends, Form, Request
from markupsafe import Markup, escape
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import DomainError
from app.core.rotulos import opcoes as opcoes_enum, rotulo
from app.core.templates import templates
from app.models.catalogo import Area
from app.models.enums import DiaSemana, FaseArea, StatusMatricula, TipoAfastamento, TipoEvento, Turno
from app.routers.ui.deps import exigir_coordenacao
from app.schemas.afastamento import AfastamentoCreate
from app.schemas.aluno import AlunoCreate, AlunoUpdate, MatriculaItem
from app.schemas.area import AreaCreate, AreaUpdate
from app.schemas.docente import DocenteCreate, DocenteUpdate
from app.schemas.evento import EventoCreate, EventoUpdate
from app.schemas.local import LocalConfigCampo, LocalCreate, LocalUpdate
from app.schemas.preceptor import PreceptorCreate, PreceptorUpdate
from app.services import (
    afastamento as afastamento_service,
    aluno as aluno_service,
    area as area_service,
    common,
    docente as docente_service,
    evento as evento_service,
    local as local_service,
    preceptor as preceptor_service,
)

router = APIRouter(prefix="/ui", tags=["ui-cadastros"], dependencies=[Depends(exigir_coordenacao)])

VALIDOS = {"alunos", "docentes", "preceptores", "afastamentos", "locais", "eventos", "areas"}
FORM_TEMPLATE = {
    "alunos": "partials/form_aluno.html",
    "docentes": "partials/form_docente.html",
    "preceptores": "partials/form_preceptor.html",
    "afastamentos": "partials/form_afastamento.html",
    "locais": "partials/form_local.html",
    "eventos": "partials/form_evento.html",
    "areas": "partials/form_area.html",
}

META = {
    "alunos": ("Alunos", "Alunos do ciclo — prioridade, matrículas e restrições.", "Novo aluno", "remover"),
    "docentes": ("Docentes", "Catálogo permanente (soft-delete).", "Novo docente", "desativar"),
    "preceptores": ("Preceptores", "Responsáveis de campo externos (AR-1).", "Novo preceptor", "desativar"),
    "afastamentos": ("Afastamentos", "Ausências de docente/preceptor no ciclo.", "Novo afastamento", "remover"),
    "locais": ("Locais", "Slots (campo · dia · turno) ofertados no ciclo.", "Novo local", "desativar"),
    "eventos": ("Eventos", "Calendário do ciclo — feriados/recessos que bloqueiam estágio.", "Novo evento", "remover"),
    "areas": ("Áreas", "Catálogo permanente — simples, compostas e sub-áreas.", "Nova área", "remover"),
}


def _norm(s) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s or "").lower())
                   if unicodedata.category(c) != "Mn")


def _match(q: str, *campos) -> bool:
    if not q:
        return True
    alvo = " ".join(_norm(c) for c in campos)
    return _norm(q) in alvo


def _parse_preceptor(valor: str | None) -> tuple[str | None, int | None]:
    """Select único "tipo:id" → par (preceptor_tipo, preceptor_id). Vazio = sem preceptor."""
    if not valor:
        return None, None
    tipo, _id = valor.split(":", 1)
    return tipo, int(_id)


def _pill(txt: str, cor: str) -> str:
    return (f'<span class="badge" style="background:color-mix(in srgb,{cor} 18%,transparent);'
            f'color:{cor};border:1px solid color-mix(in srgb,{cor} 40%,transparent)">{escape(txt)}</span>')


def _toggle_passagem(local) -> Markup:
    """Coluna Sim/Não clicável da passagem de grupo (padrão do toggle de prioridade)."""
    on = bool(local.passagem_grupo)
    return Markup(
        f'<button class="badge {"b-concluida" if on else "b-neutral"}" style="cursor:pointer;border:0"'
        f' hx-post="/ui/locais/{local.id}/passagem" hx-target="#tbody-locais" hx-swap="innerHTML"'
        f' title="Passagem de grupo: o último encontro de um grupo é o 1º do próximo'
        f' (1 dia de sobreposição). Mais grupos cabem no ciclo; o bloco de N encontros não muda.">'
        f'{"Sim" if on else "Não"}</button>'
    )


def _toggle_intensivo(local, familia: list, irmaos: int, editavel: bool) -> Markup:
    """Coluna do grupo intensivo: um grupo só faz todos os dias do local na semana."""
    titulo = ("Grupo intensivo: um grupo só faz todos estes dias na mesma semana, "
              "termina mais cedo e libera o local antes para o próximo grupo.")
    if familia:
        dias = " + ".join(rotulo(m.dia_semana)[:3] for m in familia)
        if not editavel:
            return Markup(f'<span class="badge b-concluida" title="{titulo}">{dias}</span>')
        return Markup(
            f'<button class="badge b-concluida" style="cursor:pointer;border:0"'
            f' hx-post="/ui/locais/{local.id}/intensivo" hx-target="#tbody-locais" hx-swap="innerHTML"'
            f' title="{titulo} Clique para desligar.">{dias}</button>')
    if not irmaos or not editavel:
        return Markup('<span class="dim">—</span>')
    return Markup(
        f'<button class="badge b-neutral" style="cursor:pointer;border:0"'
        f' hx-post="/ui/locais/{local.id}/intensivo" hx-target="#tbody-locais" hx-swap="innerHTML"'
        f' title="{titulo} Clique para ligar com os outros {irmaos + 1} dias deste local.">Não</button>')


def label_area(area, areas_map) -> str:
    """Rótulo "Mãe - Sub" para sub-áreas (espelha nomeComMae do versao_2); simples = nome."""
    return area_service.nome_completo(area, areas_map)


def _area_pill(nome: str, cor: str | None) -> Markup:
    c = cor or "#64748b"
    return Markup(f'<span class="area-pill" style="background:{c}22;color:{c}">'
                  f'<span class="dt" style="background:{c}"></span>{escape(nome)}</span>')


_PALETA_AREA = ["#14b8a6", "#0ea5e9", "#f97316", "#8b5cf6", "#ec4899",
                "#f43f5e", "#eab308", "#10b981", "#6366f1", "#06b6d4"]


def _proxima_cor_area(db: Session) -> str:
    """Cor distinta para a próxima área (cicla a paleta pelo total de áreas-mãe existentes)."""
    n = db.scalar(select(func.count()).select_from(Area).where(Area.area_mae_id.is_(None))) or 0
    return _PALETA_AREA[n % len(_PALETA_AREA)]


_IC_CALOFF = ('<span class="ic"><svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" '
              'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
              '<path d="M8 2v4M16 2v4M3 10h18"/><rect x="3" y="4" width="18" height="18" rx="2"/>'
              '<path d="m9 15 6 -6"/></svg></span>')
_IC_COPIA = ('<span class="ic"><svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" '
             'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
             '<rect x="9" y="9" width="12" height="12" rx="2"/>'
             '<path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/></svg></span>')


def dados_tabela(db: Session, recurso: str, q: str | None = None,
                 inativos: bool = False) -> dict:
    """(colunas, itens, del_acao) para a página e o parcial de busca."""
    itens: list[dict] = []
    extra: dict = {}
    if recurso == "docentes":
        colunas = ["Nome", "E-mail", "Status"]
        for d in docente_service.listar(db):
            if not _match(q, d.nome, d.email):
                continue
            status = _pill("ativo", "var(--st-concluida)") if d.ativo else _pill("desligado", "var(--st-interrompida)")
            itens.append({"id": d.id, "cells": [escape(d.nome), escape(d.email or "—"), Markup(status)]})
    elif recurso == "preceptores":
        colunas = ["Nome", "E-mail", "Status"]
        for p in preceptor_service.listar(db):
            if not _match(q, p.nome, p.email):
                continue
            status = _pill("ativo", "var(--st-concluida)") if p.ativo else _pill("desligado", "var(--st-interrompida)")
            itens.append({"id": p.id, "cells": [escape(p.nome), escape(p.email), Markup(status)]})
    elif recurso == "eventos":
        colunas = ["Evento", "Período", "Tipo", "Estágio"]
        for e in evento_service.listar(db):
            if not _match(q, e.nome, e.tipo.value, rotulo(e.tipo)):
                continue
            periodo = f"{e.data_inicio.strftime('%d/%m')}–{e.data_fim.strftime('%d/%m')}"
            bloq = _pill("bloqueia", "var(--st-risco)") if e.bloqueia_estagio else _pill("não bloqueia", "var(--st-iniciar)")
            itens.append({"id": e.id, "cells": [escape(e.nome), periodo, escape(rotulo(e.tipo)), Markup(bloq)]})
    elif recurso == "afastamentos":
        colunas = ["Pessoa", "Tipo", "Motivo", "Período"]
        docs = {d.id: d.nome for d in docente_service.listar(db)}
        precs = {p.id: p.nome for p in preceptor_service.listar(db)}
        for a in afastamento_service.listar(db):
            nome = docs.get(a.docente_id) if a.docente_id else precs.get(a.preceptor_id, "?")
            papel = _pill("docente", "var(--st-andamento)") if a.docente_id else _pill("preceptor", "var(--st-iniciar)")
            if not _match(q, nome, a.tipo.value, rotulo(a.tipo), a.motivo or ""):
                continue
            dias = (a.data_retorno - a.data_inicio).days + 1
            periodo = (f"{a.data_inicio.strftime('%d/%m/%Y')} → {a.data_retorno.strftime('%d/%m/%Y')}"
                       f"<div class='hint'>{dias} dia(s)</div>")
            itens.append({"id": a.id, "cells": [
                Markup(f"<b>{escape(nome)}</b> {papel}"), Markup(_pill(rotulo(a.tipo), "var(--text-3)")),
                escape(a.motivo or "—"), Markup(periodo)], "editavel": False})
    elif recurso == "locais":
        from app.models.catalogo import Docente, Preceptor
        from app.models.enums import StatusAlocacao
        from app.models.escala import Alocacao
        from app.models.local import IndisponibilidadeLocal
        colunas = ["Área", "Campo / Docente", "Unidade", "Quando", "Encontros",
                   "Passagem", "Intensivo", "Ocupação", "Status"]
        areas = {a.id: a for a in db.scalars(select(Area)).all()}
        docs = {d.id: d.nome for d in db.scalars(select(Docente)).all()}
        todos = local_service.listar(db)
        extra = {"inativos_n": sum(1 for l in todos if not l.ativo), "mostrar_inativos": inativos}
        from app.models.enums import StatusCiclo
        from app.services.motor.calendario import IDX_DIA
        ciclo_atual = common.get_ciclo_ativo(db)
        no_bootstrap = ciclo_atual is not None and ciclo_atual.status == StatusCiclo.rascunho
        familias: dict[int, list] = {}
        dias_campo: dict[tuple, int] = {}
        for l in todos:
            if l.intensivo_ancora_id is not None:
                familias.setdefault(l.intensivo_ancora_id, []).append(l)
            if l.ativo:
                k = (l.area_id, (l.unidade or "").strip().lower(), l.campo.strip().lower())
                dias_campo[k] = dias_campo.get(k, 0) + 1
        for fam in familias.values():
            fam.sort(key=lambda m: (IDX_DIA[m.dia_semana], m.id))
        for l in todos:
            if not l.ativo and not inativos:
                continue
            ar = areas.get(l.area_id)
            an = label_area(ar, areas) if ar else "?"
            if not _match(q, l.campo, an, l.dia_semana.value, rotulo(l.dia_semana)):
                continue
            doc = docs.get(l.docente_id, "")
            prec = ""
            if l.preceptor_id:
                prec = docs.get(l.preceptor_id, "") if l.preceptor_tipo == "docente" \
                    else (db.get(Preceptor, l.preceptor_id).nome if db.get(Preceptor, l.preceptor_id) else "")
            uso = db.scalar(select(func.count()).select_from(Alocacao).where(
                Alocacao.local_id == l.id, Alocacao.status == StatusAlocacao.ativa)) or 0
            indisp = db.scalar(select(func.count()).select_from(IndisponibilidadeLocal).where(
                IndisponibilidadeLocal.local_id == l.id)) or 0
            campo = (f"<b>{escape(l.campo)}</b><div class='hint'>{escape(doc)}"
                     + (f" · <span class='dim'>preceptor:</span> {escape(prec)}" if prec else "") + "</div>")
            status = _pill("ativo", "var(--st-concluida)") if l.ativo else _pill("inativo", "var(--st-interrompida)")
            if indisp:
                status += " " + _pill(f"{indisp} indisp.", "var(--st-risco)")
            if not l.ativo:
                itens.append({"id": l.id, "inativo": True, "editavel": False, "cells": [
                    _area_pill(an, ar.cor if ar else None), Markup(campo),
                    escape(l.unidade or "—"),
                    f"{rotulo(l.dia_semana)} · {rotulo(l.turno)} · {l.hora_inicio.strftime('%H:%M')}–{l.hora_fim.strftime('%H:%M')}",
                    Markup(f"<b>{l.numero_encontros}</b> <span class='dim'>enc.</span>"),
                    "—", "—", f"{uso}/{l.capacidade} vagas", Markup(status)],
                    "acoes_html": Markup(
                        f'<button class="btn btn-secondary btn-sm" hx-post="/ui/locais/{l.id}/reativar"'
                        f' hx-target="#tbody-locais" hx-swap="innerHTML">Reativar</button>')})
                continue
            acoes = (f'<button class="icon-btn" title="Indisponibilidade" hx-get="/ui/locais/{l.id}/indisponibilidade"'
                     f' hx-target="#modal-root" hx-swap="innerHTML">{_IC_CALOFF}</button>'
                     f'<button class="icon-btn" title="Duplicar para outro dia" hx-get="/ui/locais/{l.id}/duplicar"'
                     f' hx-target="#modal-root" hx-swap="innerHTML">{_IC_COPIA}</button>')
            itens.append({"id": l.id, "cells": [
                _area_pill(an, ar.cor if ar else None), Markup(campo),
                escape(l.unidade or "—"),
                f"{rotulo(l.dia_semana)} · {rotulo(l.turno)} · {l.hora_inicio.strftime('%H:%M')}–{l.hora_fim.strftime('%H:%M')}",
                Markup(f"<b>{l.numero_encontros}</b> <span class='dim'>enc.</span>"),
                _toggle_passagem(l),
                _toggle_intensivo(
                    l, familias.get(l.intensivo_ancora_id, []),
                    dias_campo.get((l.area_id, (l.unidade or "").strip().lower(),
                                    l.campo.strip().lower()), 1) - 1,
                    no_bootstrap),
                f"{uso}/{l.capacidade} vagas", Markup(status)], "acoes_html": Markup(acoes)})
    elif recurso == "alunos":
        colunas = ["Aluno", "Matrícula", "Sem.", "Prioridade", "Áreas"]
        for al in aluno_service.listar(db):
            if not _match(q, al.nome, al.matricula):
                continue
            n_mats = len([m for m in al.matriculas if m.status == StatusMatricula.em_andamento])
            link = f'<a href="/ui/alunos/{al.id}" style="color:var(--primary);font-weight:600">{escape(al.nome)}</a>'
            chk = ("checked" if al.prioridade else "")
            prio = (f'<label class="check {"on" if al.prioridade else ""}" style="margin:0;padding:.15rem .5rem">'
                    f'<input type="checkbox" {chk} hx-post="/ui/alunos/{al.id}/prioridade" hx-trigger="change" hx-swap="none">'
                    f'<span>prioridade</span></label>')
            itens.append({"id": al.id, "cells": [Markup(link), escape(al.matricula),
                          str(al.semestre or "—"), Markup(prio), str(n_mats)]})
    elif recurso == "areas":
        colunas = ["Área", "Carga", "Fase", "Tipo"]
        amap = {a.id: a for a in area_service.listar(db)}
        for a in area_service.listar(db):
            tipo = "composta" if a.composta else ("sub-área" if a.area_mae_id else "simples")
            if not _match(q, a.nome, tipo):
                continue
            cor = a.cor or (amap[a.area_mae_id].cor if a.area_mae_id in amap else None)
            pill = _area_pill(label_area(a, amap), cor)
            prereq = " <span class='badge b-iniciar'>pré-req</span>" if a.pre_requisito else ""
            itens.append({"id": a.id, "cells": [
                Markup(f"{pill}{prereq}"), f"{a.carga_exigida}h", rotulo(a.fase), tipo]})
    else:
        colunas = []
    return {"recurso": recurso, "colunas": colunas, "itens": itens, "del_acao": META[recurso][3],
            **extra}


def dados_alunos(db: Session) -> dict:
    """Alunos separados por FASE (7 / 9_10), com contagem de matrículas — espelha alunos.js."""
    from app.services.common import fase_do_aluno
    fase7, fase910 = [], []
    for al in aluno_service.listar(db):
        mats = al.matriculas
        row = {
            "id": al.id, "nome": al.nome, "matricula": al.matricula, "email": al.email,
            "semestre": al.semestre, "prioridade": al.prioridade,
            "em_and": sum(1 for m in mats if m.status == StatusMatricula.em_andamento),
            "conc": sum(1 for m in mats if m.status == StatusMatricula.concluida),
        }
        (fase7 if fase_do_aluno(al.semestre).value == "7" else fase910).append(row)
    return {"fase7": fase7, "fase910": fase910}


def _render_linhas(request: Request, db: Session, recurso: str, q: str | None = None,
                   inativos: bool | None = None):
    if recurso == "alunos":
        from app.models.enums import StatusCiclo
        from app.routers.ui.alunos_op import ctx_op
        from app.services.common import get_ciclo_ativo
        ciclo = get_ciclo_ativo(db)
        if ciclo is not None and ciclo.status == StatusCiclo.em_andamento:
            return templates.TemplateResponse(request, "partials/alunos_op_conteudo.html", ctx_op(db))
        return templates.TemplateResponse(request, "partials/alunos_conteudo.html", dados_alunos(db))
    if inativos is None:
        inativos = request.query_params.get("inativos") in ("1", "on", "true")
    ctx = dados_tabela(db, recurso, q, inativos=inativos)
    resp = templates.TemplateResponse(request, "partials/linhas.html", ctx)
    return resp


def _ok(resp, msg: str):
    resp.headers["HX-Trigger"] = json.dumps({"fechar-modal": True, "toast": {"msg": msg, "tipo": "success"}})
    return resp


def _no_bootstrap(request: Request) -> bool:
    """True quando a ação foi disparada de dentro do wizard (/ui/bootstrap)."""
    return "/bootstrap" in (request.headers.get("HX-Current-URL") or "")


def _na_pagina_eventos(request: Request) -> bool:
    """True quando a ação veio da página de operação /ui/eventos (vista agrupada, item 19)."""
    url = request.headers.get("HX-Current-URL") or ""
    return "/eventos" in url and "/bootstrap" not in url


def _evento_recarregar(recurso: str) -> str | None:
    return {"areas": "recarregar-areas", "locais": "recarregar-locais"}.get(recurso)


def _alvo_form(request: Request, recurso: str) -> str:
    """Alvo do modal por contexto."""
    if recurso in ("areas", "locais") and _no_bootstrap(request):
        return "#bs-areas" if recurso == "areas" else "#bs-locais"
    if recurso == "eventos" and _na_pagina_eventos(request):
        return "#eventos-conteudo"
    return f"#tbody-{recurso}"


def _render_secao3(request: Request, db: Session, recurso: str):
    """Conteúdo da etapa 3a (áreas) ou 3b (locais + slots) para re-render reativo."""
    from app.routers.ui.bootstrap import ctx_areas, ctx_locais
    if recurso == "areas":
        return templates.TemplateResponse(request, "partials/passo3a.html", ctx_areas(db))
    return templates.TemplateResponse(request, "partials/passo3b.html", ctx_locais(db))


def _render_pos_mutacao(request: Request, db: Session, recurso: str):
    """Após criar/editar área ou local: no bootstrap devolve a seção 3a/3b (atualiza tabela E
    slots); fora dele, a tabela genérica.
    """
    if recurso in ("areas", "locais") and _no_bootstrap(request):
        return _render_secao3(request, db, recurso)
    if recurso == "eventos" and _na_pagina_eventos(request):
        from app.routers.ui.paginas import _ctx_eventos
        return templates.TemplateResponse(request, "partials/eventos_conteudo.html",
                                          _ctx_eventos(db, "lista", None))
    return _render_linhas(request, db, recurso)


def _areas_check(db: Session, amap: dict, leaf, semestre: int, matric: dict, is_edit: bool) -> list[dict]:
    """Checkboxes de matrícula gated por fase (§4)"""
    from app.services.common import fase_do_aluno
    fase7 = fase_do_aluno(semestre).value == "7"
    out = []
    for a in leaf:
        relevante = a.pre_requisito if fase7 else (not a.pre_requisito)
        marcado = (a.id in matric) if is_edit else relevante
        out.append({
            "id": a.id, "label": label_area(a, amap), "cor": a.cor,
            "marcado": marcado, "disabled": not relevante,
            "concluida": matric.get(a.id) == StatusMatricula.concluida,
        })
    return out


def _obter(db: Session, recurso: str, id_: int):
    return {
        "docentes": docente_service.obter, "preceptores": preceptor_service.obter,
        "eventos": evento_service.obter, "locais": local_service.obter,
        "afastamentos": afastamento_service.obter, "areas": area_service.obter,
        "alunos": aluno_service.obter_model,
    }[recurso](db, id_)


def _linhas_dia(obj, enviado) -> list[dict]:
    """Linhas de dia do form do local: a do slot em edição, as que voltaram de um envio com erro
    (para não obrigar a redigitar o lote) ou uma linha padrão.
    """
    if obj is not None:
        return [{"dia": obj.dia_semana.value, "turno": obj.turno.value,
                 "ini": obj.hora_inicio.strftime("%H:%M"), "fim": obj.hora_fim.strftime("%H:%M")}]
    if enviado is not None and enviado.getlist("dia_semana"):
        return [{"dia": d, "turno": t, "ini": i, "fim": f_} for d, t, i, f_ in zip(
            enviado.getlist("dia_semana"), enviado.getlist("turno"),
            enviado.getlist("hora_inicio"), enviado.getlist("hora_fim"))]
    return [{"dia": "segunda", "turno": "manha", "ini": "08:00", "fim": "12:00"}]


def _form_ctx(db: Session, recurso: str, obj, semestre_novo: int = 9, enviado=None) -> dict:
    ctx: dict = {"obj": obj, "erro": ""}
    if recurso == "eventos":
        ctx["tipos"] = opcoes_enum(TipoEvento)
    elif recurso == "afastamentos":
        pessoas = [(f"d:{d.id}", f"{d.nome} (docente)") for d in docente_service.listar(db, incluir_inativos=False)]
        pessoas += [(f"p:{p.id}", f"{p.nome} (preceptor)") for p in preceptor_service.listar(db, incluir_inativos=False)]
        ctx["pessoas"] = pessoas
        ctx["tipos"] = opcoes_enum(TipoAfastamento)
    elif recurso == "areas":
        ctx["fases"] = [(FaseArea._9_10.value, "9º/10º (demais)"), (FaseArea._7.value, "7º (mini-ciclo)")]
        subs = []
        if obj is not None:
            subs = db.scalars(select(Area).where(
                Area.area_mae_id == obj.id, Area.ativa.is_(True)).order_by(Area.nome)).all()
        ctx["subs"] = subs
        ctx["subs_soma"] = sum(s.carga_exigida for s in subs)
        if obj is not None and obj.area_mae_id:
            ctx["maes"] = [("", "Nenhuma (vira área simples)")] + [
                (a.id, a.nome) for a in area_service.listar(db)
                if a.area_mae_id is None and a.id != obj.id]
    elif recurso in ("locais", "alunos"):
        leaf = area_service.listar_leaf(db)
        ctx["areas"] = [(a.id, a.nome) for a in leaf]
        if recurso == "alunos":
            from app.models.local import Local
            from app.models.enums import StatusCiclo
            from app.services.common import fase_do_aluno, get_ciclo_ativo
            ciclo = get_ciclo_ativo(db)
            ctx["is_bootstrap"] = bool(ciclo and ciclo.status == StatusCiclo.rascunho)
            amap = {a.id: a for a in db.scalars(select(Area)).all()}
            matric = {m.area_id: m.status for m in obj.matriculas} if obj else {}
            sem = obj.semestre if obj else semestre_novo
            ctx["semestre_default"] = sem
            ctx["areas_check"] = _areas_check(db, amap, leaf, sem, matric, obj is not None)
            bloq = {r.local_id for r in obj.restricoes_local} if obj else set()
            locs = db.scalars(select(Local).where(Local.ciclo_id == ciclo.id, Local.ativo.is_(True)).order_by(Local.campo)).all() if ciclo else []
            if fase_do_aluno(sem).value == "7":
                prereq = {a.id for a in amap.values() if a.pre_requisito}
                prereq |= {a.id for a in amap.values() if a.area_mae_id in prereq}
                locs = [l for l in locs if l.area_id in prereq]
            grupos: dict[int, dict] = {}
            for l in locs:
                ar = amap.get(l.area_id)
                g = grupos.setdefault(l.area_id, {"label": label_area(ar, amap) if ar else "?",
                                                  "cor": ar.cor if ar else "#64748b", "locais": []})
                g["locais"].append({"id": l.id, "campo": l.campo, "dia": rotulo(l.dia_semana),
                                    "turno": rotulo(l.turno), "disponivel": l.id not in bloq})
            ctx["restr_areas"] = list(grupos.values())
        if recurso == "locais":
            ctx["linhas_dia"] = _linhas_dia(obj, enviado)
            from app.models.enums import StatusCiclo
            _cic = common.get_ciclo_ativo(db)
            ctx["no_bootstrap"] = _cic is not None and _cic.status == StatusCiclo.rascunho
            ctx["familia"] = local_service.familia(db, obj) if obj is not None else []
            ctx["v"] = {k: enviado.get(k) for k in enviado.keys()} if obj is None and enviado else {}
            if obj is None and enviado:
                ctx["v"]["passagem_grupo"] = "passagem_grupo" in enviado
            ctx["dias"] = opcoes_enum(DiaSemana)
            ctx["turnos"] = opcoes_enum(Turno)
            ctx["docentes"] = [(d.id, d.nome) for d in docente_service.listar(db, incluir_inativos=False)]
            ctx["preceptores"] = (
                [(f"externo:{p.id}", f"{p.nome} (externo)")
                 for p in preceptor_service.listar(db, incluir_inativos=False)]
                + [(f"docente:{d.id}", f"{d.nome} (docente)")
                   for d in docente_service.listar(db, incluir_inativos=False)]
            )
            ctx["preceptor_atual"] = (
                f"{obj.preceptor_tipo}:{obj.preceptor_id}"
                if obj is not None and obj.preceptor_tipo and obj.preceptor_id
                else ctx["v"].get("preceptor", "")
            )
    return ctx


def _render_form(request: Request, db: Session, recurso: str, obj, erro: str = "",
                 semestre_novo: int = 9, enviado=None):
    ctx = _form_ctx(db, recurso, obj, semestre_novo=semestre_novo, enviado=enviado)
    ctx["erro"] = erro
    ctx["target"] = _alvo_form(request, recurso)
    resp = templates.TemplateResponse(request, FORM_TEMPLATE[recurso], ctx)
    if erro:
        resp.headers["HX-Retarget"] = "#modal-root"
        resp.headers["HX-Reswap"] = "innerHTML"
    return resp


@router.get("/{recurso}/form")
def form_novo(recurso: str, request: Request, semestre: int = 9, db: Session = Depends(get_db)):
    if recurso not in VALIDOS:
        return templates.TemplateResponse(request, "partials/vazio.html", {}, status_code=404)
    return _render_form(request, db, recurso, None, semestre_novo=semestre)


@router.get("/alunos/matriculas-check")
def alunos_matriculas_check(request: Request, semestre: int = 9, aluno_id: int | None = None,
                            db: Session = Depends(get_db)):
    """Re-render reativo dos checkboxes de matrícula quando o semestre muda no form."""
    amap = {a.id: a for a in db.scalars(select(Area)).all()}
    leaf = area_service.listar_leaf(db)
    obj = aluno_service.obter_model(db, aluno_id) if aluno_id else None
    matric = {m.area_id: m.status for m in obj.matriculas} if obj else {}
    checks = _areas_check(db, amap, leaf, semestre, matric, obj is not None)
    return templates.TemplateResponse(request, "partials/alunos_matriculas_check.html",
                                      {"areas_check": checks})


@router.get("/{recurso}/{id_}/form")
def form_editar(recurso: str, id_: int, request: Request, db: Session = Depends(get_db)):
    return _render_form(request, db, recurso, _obter(db, recurso, id_))


@router.get("/{recurso}/linhas")
def linhas(recurso: str, request: Request, q: str = "", db: Session = Depends(get_db)):
    return _render_linhas(request, db, recurso, q)


def _sincronizar_composta(db: Session, mae_id: int) -> None:
    """Composta e CH da mãe derivam das sub-áreas ofertadas (`area.recalcular_mae`)."""
    area_service.recalcular_mae(db, mae_id)
    common.commit(db, "Não foi possível atualizar a área composta.")


@router.post("/areas/{mae_id}/subareas")
def area_add_subarea(mae_id: int, request: Request, sub_nome: str = Form(""),
                     sub_carga: int = Form(0), db: Session = Depends(get_db)):
    mae = area_service.obter(db, mae_id)
    erro = ""
    if sub_nome.strip() and sub_carga > 0:
        try:
            area_service.criar(db, AreaCreate(nome=sub_nome.strip(), carga_exigida=sub_carga,
                                              fase=mae.fase, cor=mae.cor, area_mae_id=mae_id, composta=False))
            _sincronizar_composta(db, mae_id)
        except DomainError as e:
            erro = e.mensagem
    else:
        erro = "Informe o nome da sub-área e uma carga horária maior que zero."
    resp = _render_form(request, db, "areas", area_service.obter(db, mae_id), erro=erro)
    resp.headers["HX-Trigger"] = json.dumps({"recarregar-areas": True})
    return resp


@router.delete("/areas/{sub_id}/subarea")
def area_del_subarea(sub_id: int, request: Request, db: Session = Depends(get_db)):
    sub = area_service.obter(db, sub_id)
    mae_id = sub.area_mae_id
    erro = ""
    try:
        area_service.remover(db, sub_id)
        if mae_id:
            _sincronizar_composta(db, mae_id)
    except DomainError as e:
        erro = e.mensagem
    mae = area_service.obter(db, mae_id) if mae_id else None
    resp = _render_form(request, db, "areas", mae, erro=erro)
    resp.headers["HX-Trigger"] = json.dumps({"recarregar-areas": True, "recarregar-locais": True})
    return resp


_GATILHOS_OFERTA = {"recarregar-areas": True, "recarregar-locais": True}


@router.get("/areas/{area_id}/remover")
def area_remover_confirmar(area_id: int, request: Request, db: Session = Depends(get_db)):
    """Modal de confirmação com o IMPACTO (sub-áreas, locais, matrículas, grupos)."""
    return templates.TemplateResponse(request, "partials/remover_area_modal.html",
                                      {"impacto": area_service.impacto_remocao(db, area_id), "erro": ""})


@router.delete("/areas/{area_id}/do-ciclo")
def area_remover_do_ciclo(area_id: int, request: Request, db: Session = Depends(get_db)):
    """Executa a remoção. Sub-área volta para o modal da mãe (onde costuma ser removida)"""
    from fastapi import Response
    area = area_service.obter(db, area_id)
    mae_id, nome = area.area_mae_id, area.nome
    try:
        imp = area_service.remover(db, area_id)
    except DomainError as e:
        return templates.TemplateResponse(request, "partials/remover_area_modal.html", {
            "impacto": area_service.impacto_remocao(db, area_id), "erro": e.mensagem})
    partes = [f"{imp.locais} " + ("local" if imp.locais == 1 else "locais")]
    if imp.matriculas:
        partes.append(f"{imp.matriculas} matrícula" + ("s" if imp.matriculas != 1 else "")
                      + " cancelada" + ("s" if imp.matriculas != 1 else ""))
    msg = f"{nome} removida deste ciclo ({', '.join(partes)})."
    gatilhos = {**_GATILHOS_OFERTA, "toast": {"msg": msg, "tipo": "success"}}
    if mae_id and db.get(Area, mae_id) is not None:
        resp = _render_form(request, db, "areas", area_service.obter(db, mae_id))
    else:
        resp = Response(status_code=200)
        gatilhos["fechar-modal"] = True
    resp.headers["HX-Trigger"] = json.dumps(gatilhos)
    return resp


@router.post("/areas/{area_id}/trazer-de-volta")
def area_trazer_de_volta(area_id: int, db: Session = Depends(get_db)):
    from fastapi import Response
    area = area_service.trazer_de_volta(db, area_id)
    resp = Response(status_code=204)
    resp.headers["HX-Trigger"] = json.dumps({**_GATILHOS_OFERTA, "toast": {
        "msg": f"{area.nome} voltou para a oferta. Cadastre os locais dela neste ciclo.",
        "tipo": "success"}})
    return resp


def _dias_do_form(form) -> list[dict]:
    """Linhas de dia do form do local (campos repetidos: um valor por linha)."""
    dias, turnos = form.getlist("dia_semana"), form.getlist("turno")
    inicios, fins = form.getlist("hora_inicio"), form.getlist("hora_fim")
    if not dias:
        raise DomainError("Informe ao menos um dia da semana.")
    if not (len(dias) == len(turnos) == len(inicios) == len(fins)):
        raise DomainError("Formulário incompleto: confira os dias da semana.")
    linhas = []
    for i, (dia, turno, ini, fim) in enumerate(zip(dias, turnos, inicios, fins), start=1):
        prefixo = f"Dia {i}: " if len(dias) > 1 else ""
        if not ini or not fim:
            raise DomainError(f"{prefixo}informe o início e o fim.")
        hi, hf = time.fromisoformat(ini), time.fromisoformat(fim)
        if hf <= hi:
            raise DomainError(f"{prefixo}o fim deve ser depois do início.")
        linhas.append({"dia_semana": dia, "turno": turno, "hora_inicio": hi, "hora_fim": hf})
    return linhas


def _salvar(db: Session, recurso: str, form, edit_id: int | None):
    """Chama o service da FASE 3. Levanta DomainError/ValueError em caso de problema."""
    g = form.get
    if recurso == "docentes":
        if edit_id:
            docente_service.atualizar(db, edit_id, DocenteUpdate(nome=g("nome"), email=g("email") or None, ativo="ativo" in form))
        else:
            docente_service.criar(db, DocenteCreate(nome=g("nome"), email=g("email") or None, ativo="ativo" in form))
    elif recurso == "preceptores":
        if edit_id:
            preceptor_service.atualizar(db, edit_id, PreceptorUpdate(nome=g("nome"), email=g("email"), ativo="ativo" in form))
        else:
            preceptor_service.criar(db, PreceptorCreate(nome=g("nome"), email=g("email"), ativo="ativo" in form))
    elif recurso == "eventos":
        payload = dict(nome=g("nome"), tipo=g("tipo"), data_inicio=g("data_inicio"),
                       data_fim=g("data_fim") or None, bloqueia_estagio="bloqueia_estagio" in form)
        if edit_id:
            evento_service.atualizar(db, edit_id, EventoUpdate(**payload))
        else:
            evento_service.criar(db, EventoCreate(**payload))
    elif recurso == "afastamentos":
        pessoa = g("pessoa") or ""
        docente_id = int(pessoa[2:]) if pessoa.startswith("d:") else None
        preceptor_id = int(pessoa[2:]) if pessoa.startswith("p:") else None
        afastamento_service.criar(db, AfastamentoCreate(
            docente_id=docente_id, preceptor_id=preceptor_id, tipo=g("tipo"),
            motivo=g("motivo") or None, data_inicio=g("data_inicio"), data_retorno=g("data_retorno")))
    elif recurso == "locais":
        doc = g("docente_id")
        enc = int(g("numero_encontros"))
        prec_tipo, prec_id = _parse_preceptor(form.get("preceptor"))
        comum = dict(area_id=int(g("area_id")), campo=g("campo"), unidade=g("unidade") or None,
                     capacidade=int(g("capacidade")), docente_id=int(doc) if doc else None,
                     preceptor_tipo=prec_tipo, preceptor_id=prec_id,
                     numero_encontros=enc, passagem_grupo="passagem_grupo" in form)
        slots = []
        for dia in _dias_do_form(form):
            hi, hf = dia["hora_inicio"], dia["hora_fim"]
            horas_sessao = round(((hf.hour * 60 + hf.minute) - (hi.hour * 60 + hi.minute)) / 60, 2)
            slots.append({**comum, **dia, "horas_sessao": horas_sessao,
                          "carga_horaria": max(1, round(enc * horas_sessao))})
        if edit_id:
            local_service.atualizar(db, edit_id, LocalUpdate(**slots[0]))
        else:
            local_service.criar_varios(db, [LocalCreate(**s) for s in slots],
                                       intensivo="intensivo" in form)
    elif recurso == "areas":
        carga = int(g("carga_exigida") or g("carga_horaria") or 0)
        if edit_id:
            extra = {}
            if "area_mae_id" in form:
                extra["area_mae_id"] = int(g("area_mae_id")) if g("area_mae_id") else None
            if carga > 0:
                extra["carga_exigida"] = carga
            area_service.atualizar(db, edit_id, AreaUpdate(
                nome=g("nome"), fase=g("fase"),
                pre_requisito="pre_requisito" in form, **extra))
            area_id = edit_id
        else:
            nova = area_service.criar(db, AreaCreate(
                nome=g("nome"), carga_exigida=carga, fase=g("fase"),
                pre_requisito="pre_requisito" in form, composta=False,
                area_mae_id=None, cor=_proxima_cor_area(db)))
            area_id = nova.id
        sub_nome = (g("sub_nome") or "").strip()
        sub_carga = int(g("sub_carga") or 0)
        if sub_nome and sub_carga > 0:
            mae = db.get(Area, area_id)
            try:
                area_service.criar(db, AreaCreate(
                    nome=sub_nome, carga_exigida=sub_carga, fase=mae.fase, cor=mae.cor,
                    area_mae_id=area_id, composta=False))
            except DomainError:
                pass
        _sincronizar_composta(db, area_id)
    elif recurso == "alunos":
        from app.models.local import Local
        from app.services.common import get_ciclo_ativo
        areas = [int(a) for a in form.getlist("area")]
        disp = {int(x) for x in form.getlist("disp")}
        ciclo = get_ciclo_ativo(db)
        ativos = db.scalars(select(Local).where(Local.ciclo_id == ciclo.id, Local.ativo.is_(True))).all() if ciclo else []
        bloq = [l.id for l in ativos if l.id not in disp]
        semestre = int(g("semestre")) if g("semestre") else None
        if edit_id:
            aluno_service.atualizar(db, edit_id, AlunoUpdate(
                nome=g("nome"), matricula=g("matricula"), email=g("email") or None,
                semestre=semestre, prioridade="prioridade" in form))
            aluno_service.sincronizar_matriculas(db, edit_id, [MatriculaItem(area_id=a) for a in areas])
            aluno_service.salvar_restricoes(db, edit_id, bloq)
        else:
            aluno_service.criar(db, AlunoCreate(
                nome=g("nome"), matricula=g("matricula"), email=g("email") or None, semestre=semestre,
                prioridade="prioridade" in form, matriculas=[MatriculaItem(area_id=a) for a in areas],
                locais_bloqueados=bloq))


def _mensagem_erro(exc: Exception) -> str:
    if isinstance(exc, DomainError):
        return exc.mensagem
    if isinstance(exc, ValidationError):
        e = exc.errors()[0]
        return e.get("msg", "Dados inválidos.")
    return "Não foi possível salvar. Verifique os dados."


@router.post("/{recurso}")
async def criar(recurso: str, request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    try:
        _salvar(db, recurso, form, None)
    except (DomainError, ValidationError, ValueError) as exc:
        obj = _obter(db, recurso, int(form["id"])) if form.get("id") else None
        enviado = form if recurso == "locais" and obj is None else None
        return _render_form(request, db, recurso, obj, _mensagem_erro(exc), enviado=enviado)
    return _ok(_render_pos_mutacao(request, db, recurso), "Registro criado.")


@router.put("/{recurso}/{id_}")
async def editar(recurso: str, id_: int, request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    try:
        _salvar(db, recurso, form, id_)
    except (DomainError, ValidationError, ValueError) as exc:
        return _render_form(request, db, recurso, _obter(db, recurso, id_), _mensagem_erro(exc))
    return _ok(_render_pos_mutacao(request, db, recurso), "Alterações salvas.")


@router.delete("/{recurso}/{id_}")
def remover(recurso: str, id_: int, request: Request, db: Session = Depends(get_db)):
    if recurso in ("docentes", "preceptores", "locais"):
        {"docentes": docente_service.desativar, "preceptores": preceptor_service.desativar,
         "locais": local_service.desativar}[recurso](db, id_)
        msg = "Registro desativado."
    elif recurso == "eventos":
        evento_service.remover(db, id_); msg = "Evento removido."
    elif recurso == "afastamentos":
        afastamento_service.remover(db, id_); msg = "Afastamento removido."
    elif recurso == "alunos":
        aluno_service.remover(db, id_); msg = "Aluno removido."
    elif recurso == "areas":
        area_service.remover(db, id_); msg = "Área removida deste ciclo."
    else:
        raise DomainError("Ação de remoção não disponível para este recurso.")
    if recurso in ("areas", "locais") and _no_bootstrap(request):
        from fastapi import Response
        resp = Response(status_code=204)
        resp.headers["HX-Trigger"] = json.dumps(
            {"toast": {"msg": msg, "tipo": "success"}, _evento_recarregar(recurso): True,
             "recarregar-locais": True})
        return resp
    return _ok(_render_pos_mutacao(request, db, recurso), msg)


@router.post("/alunos/{aluno_id}/prioridade")
def toggle_prioridade(aluno_id: int, request: Request, db: Session = Depends(get_db)):
    al = aluno_service.obter_model(db, aluno_id)
    aluno_service.atualizar(db, aluno_id, AlunoUpdate(prioridade=not al.prioridade))
    return _ok(_render_linhas(request, db, "alunos"), "Prioridade atualizada.")


@router.post("/locais/{local_id}/reativar")
def local_reativar(local_id: int, request: Request, db: Session = Depends(get_db)):
    local_service.reativar(db, local_id)
    msg = "Local reativado."
    if _no_bootstrap(request):
        from fastapi import Response
        resp = Response(status_code=204)
        resp.headers["HX-Trigger"] = json.dumps(
            {"toast": {"msg": msg, "tipo": "success"}, "recarregar-locais": True})
        return resp
    return _ok(_render_linhas(request, db, "locais", inativos=True), msg)


@router.post("/locais/{local_id}/passagem")
def toggle_passagem(local_id: int, request: Request, db: Session = Depends(get_db)):
    """Liga/desliga a passagem de grupo do slot direto na tabela de locais."""
    novo = not local_service.obter(db, local_id).passagem_grupo
    local_service.atualizar(db, local_id, LocalUpdate(passagem_grupo=novo))
    msg = "Passagem de grupo " + ("ativada." if novo else "desativada.")
    if _no_bootstrap(request):
        from fastapi import Response
        resp = Response(status_code=204)
        resp.headers["HX-Trigger"] = json.dumps(
            {"toast": {"msg": msg, "tipo": "success"}, "recarregar-locais": True})
        return resp
    return _ok(_render_linhas(request, db, "locais"), msg)


@router.post("/locais/{local_id}/intensivo")
def toggle_intensivo(local_id: int, request: Request, db: Session = Depends(get_db)):
    """Liga/desliga o grupo intensivo do local (junta todos os dias ativos do mesmo campo)."""
    from app.services import analise_grade
    alvo = local_service.obter(db, local_id)
    try:
        antes = analise_grade.medir_intensivo(db, alvo.ciclo, alvo)
        local = local_service.alternar_intensivo(db, local_id)
    except DomainError as exc:
        from fastapi import Response
        resp = Response(status_code=200)
        resp.headers["HX-Reswap"] = "none"
        resp.headers["HX-Trigger"] = json.dumps({"toast": {"msg": exc.mensagem, "tipo": "error"}})
        return resp
    depois = analise_grade.medir_intensivo(db, local.ciclo, local)
    msg = analise_grade.frase_efeito_intensivo(local.intensivo_ancora_id is not None, antes, depois)
    tipo = "error" if depois.get("completos", 0) < antes.get("completos", 0) else "success"
    if _no_bootstrap(request):
        from fastapi import Response
        resp = Response(status_code=204)
        resp.headers["HX-Trigger"] = json.dumps(
            {"toast": {"msg": msg, "tipo": tipo}, "recarregar-locais": True})
        return resp
    resp = _render_linhas(request, db, "locais")
    resp.headers["HX-Trigger"] = json.dumps({"toast": {"msg": msg, "tipo": tipo}})
    return resp


@router.post("/locais/{local_id}/config")
async def config_campo(local_id: int, request: Request, db: Session = Depends(get_db)):
    """Passo 'Config. de campo': define docente + preceptor (polimórfico) do slot."""
    from fastapi import Response
    form = await request.form()
    doc = form.get("docente_id")
    docente_id = int(doc) if doc else None
    ptipo, pid = _parse_preceptor(form.get("preceptor"))
    local_service.configurar_campo(
        db, local_id, LocalConfigCampo(docente_id=docente_id, preceptor_tipo=ptipo, preceptor_id=pid))
    resp = Response(status_code=204)
    resp.headers["HX-Trigger"] = json.dumps({"toast": {"msg": "Configuração salva.", "tipo": "success"}})
    return resp


@router.get("/locais/{local_id}/duplicar")
def local_duplicar(local_id: int, request: Request, db: Session = Depends(get_db)):
    """Form de NOVO local já preenchido com os dados de um slot existente: é o atalho para
    acrescentar um dia a um local que já está cadastrado. A linha de dia sugere o próximo dia da
    semana que esse campo ainda não ocupa naquele turno.
    """
    base = local_service.obter(db, local_id)
    ctx = _form_ctx(db, "locais", None)
    ctx["v"] = {"unidade": base.unidade or "", "area_id": base.area_id,
                "docente_id": base.docente_id or "", "campo": base.campo,
                "numero_encontros": base.numero_encontros, "capacidade": base.capacidade,
                "passagem_grupo": base.passagem_grupo}
    if base.preceptor_tipo and base.preceptor_id:
        ctx["preceptor_atual"] = f"{base.preceptor_tipo}:{base.preceptor_id}"
    ocupados = {l.dia_semana for l in local_service.listar(db, incluir_inativos=False)
                if l.campo == base.campo and l.area_id == base.area_id
                and (l.unidade or "") == (base.unidade or "") and l.turno == base.turno}
    semana = list(DiaSemana)
    i = semana.index(base.dia_semana)
    livre = next((d for d in semana[i + 1:] + semana[:i] if d not in ocupados), base.dia_semana)
    ctx["linhas_dia"] = [{"dia": livre.value, "turno": base.turno.value,
                          "ini": base.hora_inicio.strftime("%H:%M"),
                          "fim": base.hora_fim.strftime("%H:%M")}]
    ctx["target"] = _alvo_form(request, "locais")
    return templates.TemplateResponse(request, FORM_TEMPLATE["locais"], ctx)


@router.get("/locais/{local_id}/indisponibilidade")
def indisp_form(local_id: int, request: Request, db: Session = Depends(get_db)):
    local = local_service.obter(db, local_id)
    return templates.TemplateResponse(request, "partials/form_indisponibilidade.html",
                                      {"local": local, "erro": ""})


@router.post("/locais/{local_id}/indisponibilidade")
async def indisp_criar(local_id: int, request: Request, db: Session = Depends(get_db)):
    from app.schemas.local import IndisponibilidadeCreate
    from app.services import indisponibilidade as indisp_service
    form = await request.form()
    try:
        indisp_service.criar(db, local_id, IndisponibilidadeCreate(
            motivo=form.get("motivo") or None,
            data_inicio=form["data_inicio"], data_fim=form["data_fim"]))
    except (DomainError, ValidationError, ValueError, KeyError) as exc:
        local = local_service.obter(db, local_id)
        return templates.TemplateResponse(request, "partials/form_indisponibilidade.html",
                                          {"local": local, "erro": _mensagem_erro(exc) if not isinstance(exc, KeyError) else "Datas obrigatórias."},
                                          headers={"HX-Retarget": "#modal-root", "HX-Reswap": "innerHTML"})
    return _ok(_render_linhas(request, db, "locais"), "Indisponibilidade registrada.")


@router.post("/alunos/{aluno_id}/interromper/{area_id}")
def interromper(aluno_id: int, area_id: int, request: Request, db: Session = Depends(get_db)):
    from fastapi import Response
    from app.services import desmatricula as desmatricula_service
    desmatricula_service.desmatricular_area(db, aluno_id, area_id, None)
    resp = Response(status_code=204)
    resp.headers["HX-Redirect"] = f"/ui/alunos/{aluno_id}"
    return resp
