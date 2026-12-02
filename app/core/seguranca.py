"""Sessão e senha — as primitivas de autenticação (FASE 6)."""
from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import settings
from app.core.rotulos import rotulo
from app.models.enums import PERFIS_EDICAO, PerfilUsuario

ALGORITMO = "HS256"

COOKIE_SESSAO = "sessao"

MAX_BYTES_SENHA = 72


@dataclass(frozen=True)
class Sessao:
    """Identidade do request corrente. É o que as dependências e os templates leem."""

    usuario_id: int
    nome: str
    email: str
    perfil: PerfilUsuario
    matricula: str | None = None

    @property
    def pode_editar(self) -> bool:
        """Única pergunta que decide escrita no sistema todo."""
        return self.perfil in PERFIS_EDICAO

    @property
    def rotulo_perfil(self) -> str:
        return rotulo(self.perfil)

    @property
    def iniciais(self) -> str:
        """Avatar da sidebar: 'Maria Silva' → 'MS'."""
        partes = [p for p in self.nome.split() if p]
        if not partes:
            return "?"
        if len(partes) == 1:
            return partes[0][:2].upper()
        return (partes[0][0] + partes[-1][0]).upper()


def hash_senha(senha: str) -> str:
    """Hash bcrypt (salt embutido). Levanta ValueError se passar do limite do bcrypt."""
    bruto = senha.encode("utf-8")
    if len(bruto) > MAX_BYTES_SENHA:
        raise ValueError("senha acima do limite do bcrypt")
    return bcrypt.hashpw(bruto, bcrypt.gensalt()).decode("ascii")


def hash_sem_senha() -> str:
    """Hash que NENHUMA senha digitada casa — para conta sem senha local."""
    return bcrypt.hashpw(secrets.token_bytes(32), bcrypt.gensalt()).decode("ascii")


def senha_confere(senha: str, hash_guardado: str | None) -> bool:
    """Compara em tempo constante."""
    if not hash_guardado:
        return False
    try:
        return bcrypt.checkpw(senha.encode("utf-8")[:MAX_BYTES_SENHA], hash_guardado.encode("ascii"))
    except (ValueError, TypeError):
        return False


def criar_token(sessao: Sessao, horas: int | None = None) -> str:
    agora = datetime.now(timezone.utc)
    corpo = {
        "sub": str(sessao.usuario_id),
        "nome": sessao.nome,
        "email": sessao.email,
        "perfil": sessao.perfil.value,
        "mat": sessao.matricula,
        "iat": agora,
        "exp": agora + timedelta(hours=horas or settings.SESSAO_HORAS),
    }
    return jwt.encode(corpo, settings.SECRET_KEY, algorithm=ALGORITMO)


def ler_token(token: str | None) -> Sessao | None:
    """Devolve a `Sessao` do token, ou `None` se ausente/expirado/adulterado/de perfil que não existe mais (enum mudou entre deploys) ou que não tem mais permissão de entrar (`PERFIS_PERMITIDOS`). Nunca levanta."""
    if not token:
        return None
    try:
        corpo = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[ALGORITMO],
            options={"require": ["exp", "iat", "sub"]},
        )
        sessao = Sessao(
            usuario_id=int(corpo["sub"]),
            nome=corpo.get("nome") or "",
            email=corpo.get("email") or "",
            perfil=PerfilUsuario(corpo["perfil"]),
            matricula=corpo.get("mat"),
        )
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None
    if sessao.perfil.value not in settings.perfis_permitidos:
        return None
    return sessao
