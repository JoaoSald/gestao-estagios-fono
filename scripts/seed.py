"""Seed reproduzível dos catálogos (ciclo 2026, áreas, docentes, locais)."""
import argparse
import getpass
import sys
from pathlib import Path

from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal, engine  # noqa: E402
from app.core import auditoria  # noqa: E402
from app.core.auditoria import AcaoAuditoria  # noqa: E402
import app.models  # noqa: E402,F401  (liga a auditoria)

SEED_SQL = Path(__file__).resolve().parents[1] / "docs" / "seed_v2.sql"

TABELAS_CATALOGO = ["locais", "preceptores", "docentes", "areas", "ciclos"]


def _corpo_sql(caminho: Path) -> str:
    """Lê o seed_v2.sql e remove comentários e o BEGIN/COMMIT (a transação é controlada aqui)."""
    linhas = []
    for raw in caminho.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if s.startswith("--") or s == "":
            continue
        if s.upper() in ("BEGIN;", "COMMIT;"):
            continue
        linhas.append(raw)
    return "\n".join(linhas)


def main() -> int:
    ap = argparse.ArgumentParser(description="(Re)semeia os catálogos. APAGA ciclos e tudo que depende deles.")
    ap.add_argument("arquivo", nargs="?", default=str(SEED_SQL), help="SQL de seed (padrão: docs/seed_v2.sql)")
    ap.add_argument("--forcar", action="store_true",
                    help="roda mesmo com alunos cadastrados (o CASCADE apaga alunos, matrículas, escala…)")
    args = ap.parse_args()
    caminho = Path(args.arquivo)
    if not caminho.is_file():
        print(f"Arquivo de seed não encontrado: {caminho}", file=sys.stderr)
        return 1

    with engine.connect() as conn:
        alunos = conn.execute(text("SELECT count(*) FROM alunos")).scalar()
    if alunos and not args.forcar:
        print(f"Recusado: o banco tem {alunos} aluno(s). O seed faz TRUNCATE ... CASCADE em "
              "`ciclos` e apagaria alunos, matrículas e a escala. Se é mesmo isso, rode com "
              "--forcar (e tenha um backup).", file=sys.stderr)
        return 1

    corpo = _corpo_sql(caminho)
    with engine.begin() as conn:
        print("Limpando catálogos (TRUNCATE ... RESTART IDENTITY CASCADE)…")
        conn.execute(text(
            "TRUNCATE TABLE " + ", ".join(TABELAS_CATALOGO) + " RESTART IDENTITY CASCADE"
        ))
        print(f"Inserindo seed de {caminho}…")
        conn.exec_driver_sql(corpo)

    with engine.connect() as conn:
        print("\n[OK] Seed aplicado. Contagens:")
        for t in ["ciclos", "areas", "docentes", "preceptores", "locais"]:
            n = conn.execute(text(f"SELECT count(*) FROM {t}")).scalar()
            print(f"   - {t:12s}: {n}")


    # SQL cru não passa pelos eventos do ORM: a auditoria é registrada explicitamente.
    with auditoria.contexto_script("seed", operador=getpass.getuser()), SessionLocal() as db:
        auditoria.registrar(db, AcaoAuditoria.SCRIPT, dados={
            "script": "seed", "arquivo": caminho.name, "forcar": args.forcar,
            "tabelas_truncadas": TABELAS_CATALOGO, "alunos_antes": alunos,
        })
        db.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
