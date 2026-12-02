"""Conformidade com a Nota Técnica Nº 02/2026 — SETIC."""
from __future__ import annotations

import jwt
import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError

import tests.factories as f
from app.core import auditoria
from app.core.auditoria import AcaoAuditoria
from app.core.config import TODOS_OS_PERFIS, Settings, settings
from app.core.errors import DomainError
from app.core.seguranca import ALGORITMO, COOKIE_SESSAO, criar_token, ler_token
from app.models.auditoria import Auditoria
from app.models.catalogo import Docente
from app.models.enums import PerfilUsuario
from app.models.operacao import FilaRemanejo
from app.services import usuario as usuario_service

URL = "postgresql+psycopg2://x:y@localhost/z"


def _trilha(db, **filtro):
    q = select(Auditoria).order_by(Auditoria.id)
    for campo, valor in filtro.items():
        q = q.where(getattr(Auditoria, campo) == valor)
    return list(db.scalars(q).all())


def test_inclusao_alteracao_e_exclusao_saem_na_trilha_com_usuario(client, db_session):
    r = client.post("/docentes", json={"nome": "Docente Auditada", "email": "aud@ufcspa.edu.br"})
    assert r.status_code == 201, r.text
    did = str(r.json()["id"])

    inc = _trilha(db_session, entidade="docentes", registro_id=did, acao=AcaoAuditoria.INCLUSAO)
    assert len(inc) == 1
    assert inc[0].usuario_id is not None and inc[0].usuario_email.endswith("@ufcspa.edu.br")
    assert inc[0].quando is not None and inc[0].quando.tzinfo is not None
    assert inc[0].rota == "POST /docentes"
    assert inc[0].dados["nome"] == "Docente Auditada"

    client.patch(f"/docentes/{did}", json={"nome": "Docente Renomeada"})
    alt = _trilha(db_session, entidade="docentes", registro_id=did, acao=AcaoAuditoria.ALTERACAO)
    assert alt and alt[-1].dados["nome"] == ["Docente Auditada", "Docente Renomeada"]
    assert alt[-1].usuario_id == inc[0].usuario_id

    db_session.delete(db_session.get(Docente, int(did)))
    db_session.flush()
    exc = _trilha(db_session, entidade="docentes", registro_id=did, acao=AcaoAuditoria.EXCLUSAO)
    assert len(exc) == 1 and exc[0].dados["nome"] == "Docente Renomeada"


def test_exclusao_em_lote_registra_ids_afetados(db_session):
    from app.models.ciclo import Ciclo
    from datetime import date

    ciclo = db_session.scalars(select(Ciclo)).first()
    fila = FilaRemanejo(ciclo_id=ciclo.id, quando=date.today(), texto="pendência de teste")
    db_session.add(fila)
    db_session.flush()

    db_session.execute(delete(FilaRemanejo).where(FilaRemanejo.ciclo_id == ciclo.id))
    lote = _trilha(db_session, entidade="fila_remanejo", acao=AcaoAuditoria.EXCLUSAO_EM_LOTE)
    assert lote and fila.id in lote[-1].dados["ids"]


def test_senha_nunca_vai_para_a_trilha(db_session):
    u = f.usuario(db_session, PerfilUsuario.coordenacao)
    linha = _trilha(db_session, entidade="usuarios", registro_id=str(u.id),
                    acao=AcaoAuditoria.INCLUSAO)[0]
    assert linha.dados["senha_hash"] == "***"


def test_linha_de_auditoria_nao_pode_ser_alterada(db_session):
    """Gatilho no banco: a trilha é somente-inclusão para UPDATE."""
    auditoria.registrar(db_session, AcaoAuditoria.SCRIPT, dados={"t": 1})
    nested = db_session.begin_nested()
    with pytest.raises(DBAPIError):
        db_session.execute(text("UPDATE auditoria SET acao = 'x'"))
    nested.rollback()


def test_script_identificado_na_trilha(db_session):
    with auditoria.contexto_script("teste", operador="operador@ufcspa.edu.br"):
        db_session.add(Docente(nome="Via Script"))
        db_session.flush()
    linha = _trilha(db_session, entidade="docentes", acao=AcaoAuditoria.INCLUSAO)[-1]
    assert linha.rota == "script:teste" and linha.usuario_email == "operador@ufcspa.edu.br"


def test_login_logout_e_falha_registrados(cliente_anonimo, db_session):
    u = f.usuario(db_session, PerfilUsuario.coordenacao)

    r = cliente_anonimo.post("/login", data={"email": u.email, "senha": "errada!!"},
                             follow_redirects=False)
    assert r.status_code == 401
    falha = _trilha(db_session, acao=AcaoAuditoria.LOGIN_FALHA, usuario_email=u.email)
    assert falha and falha[-1].dados["motivo"] == "senha_incorreta"

    r = cliente_anonimo.post("/login", data={"email": u.email, "senha": f.SENHA_TESTE},
                             follow_redirects=False)
    assert r.status_code == 303
    assert _trilha(db_session, acao=AcaoAuditoria.LOGIN, usuario_id=u.id)

    r = cliente_anonimo.post("/logout", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert _trilha(db_session, acao=AcaoAuditoria.LOGOUT, usuario_id=u.id)


def test_logout_por_get_nao_existe_mais(client):
    assert client.get("/logout").status_code == 405


def test_bloqueio_por_forca_bruta(cliente_anonimo, db_session):
    u = f.usuario(db_session, PerfilUsuario.coordenacao)
    for _ in range(settings.LOGIN_MAX_TENTATIVAS):
        cliente_anonimo.post("/login", data={"email": u.email, "senha": "errada!!"})
    r = cliente_anonimo.post("/login", data={"email": u.email, "senha": f.SENHA_TESTE},
                             follow_redirects=False)
    assert r.status_code == 429
    assert "Muitas tentativas" in r.text
    assert _trilha(db_session, acao=AcaoAuditoria.LOGIN_BLOQUEADO, usuario_email=u.email)


def test_perfil_fora_do_escopo_nao_entra(db_session, monkeypatch):
    monkeypatch.setattr(settings, "PERFIS_PERMITIDOS", "coordenacao,administrador")
    u = f.usuario(db_session, PerfilUsuario.docente)
    with pytest.raises(DomainError):
        usuario_service.autenticar(db_session, u.email, f.SENHA_TESTE)
    falha = _trilha(db_session, acao=AcaoAuditoria.LOGIN_FALHA, usuario_email=u.email)[-1]
    assert falha.dados["motivo"] == "perfil_fora_do_escopo"


def test_cookie_de_perfil_fora_do_escopo_deixa_de_valer(db_session, monkeypatch):
    u = f.usuario(db_session, PerfilUsuario.aluno)
    token = criar_token(usuario_service.sessao_de(u))
    assert ler_token(token) is not None
    monkeypatch.setattr(settings, "PERFIS_PERMITIDOS", "coordenacao")
    assert ler_token(token) is None


def test_teto_de_contas_ativas(db_session, monkeypatch):
    monkeypatch.setattr(settings, "MAX_USUARIOS_ATIVOS", 1)
    f.usuario(db_session, PerfilUsuario.coordenacao)
    with pytest.raises(DomainError, match="Limite de 1 conta"):
        usuario_service.criar(db_session, "Segunda", "segunda@ufcspa.edu.br",
                              PerfilUsuario.coordenacao, senha="senha-forte-1")


def test_padrao_de_producao_e_uma_conta_so_de_coordenacao(monkeypatch):
    for var in ("PERFIS_PERMITIDOS", "MAX_USUARIOS_ATIVOS", "EXPOR_DOCS_API"):
        monkeypatch.delenv(var, raising=False)
    s = Settings(DATABASE_URL=URL, APP_ENV="prod", SECRET_KEY="k" * 40,
                 _env_file=None)
    assert s.max_usuarios_ativos == 1
    assert s.perfis_permitidos == {"coordenacao", "administrador"}
    assert s.expor_docs_api is False


def test_perfis_da_config_espelham_o_enum():
    assert set(TODOS_OS_PERFIS.split(",")) == {p.value for p in PerfilUsuario}


@pytest.mark.parametrize("chave", ["dev-inseguro-trocar", "curta"])
def test_producao_recusa_secret_key_fraca(chave):
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(DATABASE_URL=URL, APP_ENV="prod", SECRET_KEY=chave, _env_file=None)


def test_app_env_so_aceita_valores_conhecidos():
    with pytest.raises(ValueError):
        Settings(DATABASE_URL=URL, APP_ENV="producao", _env_file=None)


def test_token_sem_validade_e_recusado():
    sem_exp = jwt.encode({"sub": "1", "perfil": "coordenacao",
                          "iat": datetime.now(timezone.utc)},
                         settings.SECRET_KEY, algorithm=ALGORITMO)
    assert ler_token(sem_exp) is None
    vencido = jwt.encode({"sub": "1", "perfil": "coordenacao",
                          "iat": datetime.now(timezone.utc) - timedelta(hours=2),
                          "exp": datetime.now(timezone.utc) - timedelta(hours=1)},
                         settings.SECRET_KEY, algorithm=ALGORITMO)
    assert ler_token(vencido) is None


def test_health_nao_expoe_ambiente(cliente_anonimo):
    r = cliente_anonimo.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok", "db": "ok"}


def test_cabecalhos_de_seguranca(client):
    r = client.get("/ui/estagios")
    for cab in ("Content-Security-Policy", "X-Content-Type-Options", "X-Frame-Options",
                "Referrer-Policy"):
        assert cab in r.headers, cab
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert r.headers["Cache-Control"] == "no-store"


def test_nenhum_recurso_externo_nas_paginas(cliente_anonimo):
    """Item 7.1.3: rede interna — a página não depende de (nem vaza IP para) terceiros."""
    r = cliente_anonimo.get("/login")
    assert "fonts.googleapis" not in r.text and "fonts.gstatic" not in r.text
    assert "https://" not in r.text.split("<body")[0]
