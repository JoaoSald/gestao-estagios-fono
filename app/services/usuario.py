"""Regras de Usuários — autenticação e perfil de acesso (FASE 6)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import auditoria, seguranca
from app.core.auditoria import AcaoAuditoria
from app.core.config import settings
from app.core.errors import Conflito, DomainError
from app.core.seguranca import Sessao
from app.models.enums import PerfilUsuario
from app.models.usuario import Usuario
from app.services import common

FALHA_LOGIN = "E-mail ou senha inválidos."
BLOQUEIO_LOGIN = (
    "Muitas tentativas de acesso com este e-mail. Aguarde {minutos} minutos e tente de "
    "novo, ou procure o responsável técnico do sistema."
)


def listar(db: Session, incluir_inativos: bool = True) -> list[Usuario]:
    q = select(Usuario).order_by(Usuario.nome)
    if not incluir_inativos:
        q = q.where(Usuario.ativo.is_(True))
    return list(db.scalars(q).all())


def obter(db: Session, usuario_id: int) -> Usuario:
    return common.obter_ou_404(db, Usuario, usuario_id, "Usuário")


def por_email(db: Session, email: str) -> Usuario | None:
    """Busca sem diferenciar maiúsculas: e-mail digitado no login não é case-sensitive."""
    return db.scalars(
        select(Usuario).where(func.lower(Usuario.email) == (email or "").strip().lower())
    ).first()


def _validar_senha(senha: str) -> None:
    if len(senha) < 8:
        raise DomainError("A senha deve ter ao menos 8 caracteres.")
    if len(senha.encode("utf-8")) > seguranca.MAX_BYTES_SENHA:
        raise DomainError("A senha é longa demais (máximo de 72 caracteres).")


def criar(
    db: Session,
    nome: str,
    email: str,
    perfil: PerfilUsuario,
    senha: str | None = None,
    matricula: str | None = None,
) -> Usuario:
    email = (email or "").strip().lower()
    if not email:
        raise DomainError("Informe o e-mail do usuário.")
    if por_email(db, email) is not None:
        raise Conflito(f"Já existe um usuário com o e-mail '{email}'.")
    if senha is not None:
        _validar_senha(senha)
    _checar_teto_de_contas(db)

    usuario = Usuario(
        nome=(nome or "").strip(),
        email=email,
        senha_hash=seguranca.hash_senha(senha) if senha else seguranca.hash_sem_senha(),
        perfil=perfil,
        matricula=(matricula or None),
        created_at=datetime.now(),
    )
    db.add(usuario)
    common.commit(db, f"Não foi possível criar o usuário '{email}'.")
    db.refresh(usuario)
    return usuario


def _checar_teto_de_contas(db: Session) -> None:
    """Nota Técnica 02/2026, itens 7.1.1 e 7.1.2: uso restrito à usuária autorizada, sem contas adicionais."""
    teto = settings.max_usuarios_ativos
    if not teto:
        return
    ativos = db.scalar(select(func.count()).select_from(Usuario).where(Usuario.ativo.is_(True))) or 0
    if ativos >= teto:
        raise DomainError(
            f"Limite de {teto} conta(s) ativa(s) atingido. A autorização da SETIC (Nota "
            "Técnica 02/2026, item 7.1) não admite contas adicionais: desative a conta "
            "atual antes, ou solicite nova avaliação à SETIC."
        )


def _falhar(db: Session, email: str, usuario: Usuario | None, motivo: str) -> None:
    """Registra a falha (base do bloqueio e da trilha) e levanta o erro ÚNICO."""
    auditoria.registrar(
        db, AcaoAuditoria.LOGIN_FALHA, entidade="usuarios",
        registro_id=usuario.id if usuario else None,
        usuario_id=usuario.id if usuario else None, usuario_email=email,
        dados={"motivo": motivo},
    )
    common.commit(db)
    raise DomainError(FALHA_LOGIN, status_code=401)


def autenticar(db: Session, email: str, senha: str) -> Sessao:
    """Valida e-mail + senha e devolve a `Sessao`. Erro único para qualquer falha."""
    email_norm = (email or "").strip().lower()
    janela = settings.LOGIN_JANELA_MINUTOS
    if auditoria.falhas_recentes_de_login(db, email_norm, janela) >= settings.LOGIN_MAX_TENTATIVAS:
        auditoria.registrar(db, AcaoAuditoria.LOGIN_BLOQUEADO, usuario_email=email_norm)
        common.commit(db)
        raise DomainError(BLOQUEIO_LOGIN.format(minutos=janela), status_code=429)

    usuario = por_email(db, email_norm)
    if usuario is None:
        _falhar(db, email_norm, None, "email_desconhecido")
    if not usuario.ativo:
        _falhar(db, email_norm, usuario, "conta_inativa")
    if not seguranca.senha_confere(senha, usuario.senha_hash):
        _falhar(db, email_norm, usuario, "senha_incorreta")
    if usuario.perfil.value not in settings.perfis_permitidos:
        _falhar(db, email_norm, usuario, "perfil_fora_do_escopo")

    usuario.ultimo_acesso = datetime.now()
    auditoria.registrar(db, AcaoAuditoria.LOGIN, entidade="usuarios", registro_id=usuario.id,
                        usuario_id=usuario.id, usuario_email=usuario.email)
    common.commit(db, "Não foi possível registrar o acesso.")
    return sessao_de(usuario)


def registrar_logout(db: Session, sessao: Sessao | None) -> None:
    """Logout também é acesso (item 7.4). Sem sessão válida não há quem registrar."""
    if sessao is None:
        return
    auditoria.registrar(db, AcaoAuditoria.LOGOUT, entidade="usuarios",
                        registro_id=sessao.usuario_id, usuario_id=sessao.usuario_id,
                        usuario_email=sessao.email)
    common.commit(db)


def sessao_de(usuario: Usuario) -> Sessao:
    return Sessao(
        usuario_id=usuario.id,
        nome=usuario.nome,
        email=usuario.email,
        perfil=usuario.perfil,
        matricula=usuario.matricula,
    )


def trocar_senha(db: Session, usuario_id: int, senha_nova: str) -> Usuario:
    usuario = obter(db, usuario_id)
    _validar_senha(senha_nova)
    usuario.senha_hash = seguranca.hash_senha(senha_nova)
    common.commit(db, "Não foi possível trocar a senha.")
    db.refresh(usuario)
    return usuario


def definir_perfil(db: Session, usuario_id: int, perfil: PerfilUsuario) -> Usuario:
    usuario = obter(db, usuario_id)
    usuario.perfil = perfil
    common.commit(db, "Não foi possível alterar o perfil.")
    db.refresh(usuario)
    return usuario


def desativar(db: Session, usuario_id: int) -> Usuario:
    """Soft-delete: revoga o acesso sem apagar o registro (preserva `ultimo_acesso`)."""
    usuario = obter(db, usuario_id)
    usuario.ativo = False
    common.commit(db, "Não foi possível desativar o usuário.")
    db.refresh(usuario)
    return usuario


def existe_algum_editor(db: Session) -> bool:
    """Há alguém capaz de operar o sistema? Usado pelo script de bootstrap de contas para não deixar o sistema trancado sem nenhuma conta de coordenação."""
    return db.scalars(
        select(Usuario).where(
            Usuario.ativo.is_(True),
            Usuario.perfil.in_([PerfilUsuario.administrador, PerfilUsuario.coordenacao]),
        )
    ).first() is not None
