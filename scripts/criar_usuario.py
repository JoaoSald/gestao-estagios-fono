"""Cria (ou atualiza) uma conta de acesso — FASE 6."""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import auditoria  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.core.errors import DomainError  # noqa: E402
from app.models.enums import PerfilUsuario  # noqa: E402
from app.services import usuario as usuario_service  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Cria ou atualiza um usuário do sistema.")
    ap.add_argument("nome")
    ap.add_argument("email")
    ap.add_argument("perfil", choices=[p.value for p in PerfilUsuario])
    ap.add_argument("--matricula", default=None, help="Só para perfil aluno.")
    args = ap.parse_args()

    senha = getpass.getpass("Senha (mín. 8 caracteres): ")
    if senha != getpass.getpass("Repita a senha: "):
        print("As senhas não coincidem.", file=sys.stderr)
        return 1

    perfil = PerfilUsuario(args.perfil)
    with auditoria.contexto_script("criar_usuario", operador=getpass.getuser()):
        return _gravar(args, perfil, senha)


def _gravar(args, perfil: PerfilUsuario, senha: str) -> int:
    db = SessionLocal()
    try:
        existente = usuario_service.por_email(db, args.email)
        if existente is not None:
            usuario_service.trocar_senha(db, existente.id, senha)
            usuario_service.definir_perfil(db, existente.id, perfil)
            print(f"Usuário {args.email} atualizado (perfil {perfil.value}, senha trocada).")
            return 0
        u = usuario_service.criar(
            db, nome=args.nome, email=args.email, perfil=perfil,
            senha=senha, matricula=args.matricula,
        )
        print(f"Usuário criado: #{u.id} {u.email} · perfil {u.perfil.value}")
        return 0
    except DomainError as exc:
        print(f"Erro: {exc.mensagem}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
