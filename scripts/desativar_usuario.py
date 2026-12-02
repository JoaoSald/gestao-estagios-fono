"""Desativa uma conta de acesso (soft-delete: o registro e a trilha ficam)."""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.models  # noqa: E402,F401  (liga a auditoria)
from app.core import auditoria  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.services import usuario as usuario_service  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Desativa uma conta de acesso.")
    ap.add_argument("email")
    args = ap.parse_args()
    with auditoria.contexto_script("desativar_usuario", operador=getpass.getuser()), \
            SessionLocal() as db:
        u = usuario_service.por_email(db, args.email)
        if u is None:
            print(f"Não existe conta com o e-mail {args.email}.", file=sys.stderr)
            return 1
        usuario_service.desativar(db, u.id)
    print(f"Conta {args.email} desativada.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
