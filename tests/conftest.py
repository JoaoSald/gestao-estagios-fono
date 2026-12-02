"""Fixtures de teste."""
from __future__ import annotations

import os

# Precisa vir antes de importar `app`: a suíte exercita todos os perfis.
os.environ["PERFIS_PERMITIDOS"] = "administrador,coordenacao,docente,aluno"
os.environ["MAX_USUARIOS_ATIVOS"] = "0"
os.environ["APP_ENV"] = "dev"
os.environ.setdefault("LOG_FORMATO", "texto")
os.environ.setdefault("LOG_LEVEL", "WARNING")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

import tests.factories as factories
from app.core.database import engine, get_db
from app.core.seguranca import COOKIE_SESSAO, criar_token
from app.main import app
from app.models.ciclo import Ciclo
from app.models.enums import PerfilUsuario, StatusCiclo
from app.services import usuario as usuario_service


@pytest.fixture
def db_session():
    connection = engine.connect()
    trans = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        _ciclo_operavel(session)
        yield session
    finally:
        session.close()
        trans.rollback()
        connection.close()


def _ciclo_operavel(session: Session) -> None:
    """Põe o ciclo do seed em `em_andamento` (rollback no teardown desfaz)."""
    ciclo = session.scalars(select(Ciclo)).first()
    if ciclo is not None and ciclo.status != StatusCiclo.em_andamento:
        ciclo.status = StatusCiclo.em_andamento
        ciclo.encerrado_em = None
        session.flush()


@pytest.fixture
def _app_na_transacao(db_session):
    """O app com `get_db` apontando para a sessão revertida do teste."""
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        yield app
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def cliente_anonimo(_app_na_transacao):
    """TestClient SEM sessão — para o que se testa antes do login."""
    return TestClient(_app_na_transacao)


@pytest.fixture
def novo_cliente(_app_na_transacao, db_session):
    """Fábrica de clientes autenticados."""
    def _fazer(perfil: PerfilUsuario) -> TestClient:
        return autenticar(TestClient(_app_na_transacao), db_session, perfil)

    return _fazer


def autenticar(cliente: TestClient, db_session: Session, perfil: PerfilUsuario) -> TestClient:
    """Põe no cliente o cookie de sessão de um usuário do perfil pedido."""
    u = factories.usuario(db_session, perfil)
    cliente.cookies.set(COOKIE_SESSAO, criar_token(usuario_service.sessao_de(u)))
    return cliente


@pytest.fixture
def client(novo_cliente):
    """Cliente PADRÃO da suíte: coordenação."""
    return novo_cliente(PerfilUsuario.coordenacao)


@pytest.fixture
def cliente_coordenacao(client):
    return client


@pytest.fixture
def cliente_docente(novo_cliente):
    return novo_cliente(PerfilUsuario.docente)


@pytest.fixture
def cliente_aluno(novo_cliente):
    return novo_cliente(PerfilUsuario.aluno)
