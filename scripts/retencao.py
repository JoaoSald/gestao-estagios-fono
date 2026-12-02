"""Aplica os prazos de retenção de dados pessoais (Nota Técnica 02/2026 — SETIC, item 7.2)."""
import argparse
import getpass
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import String, cast, delete, func, literal, select, update

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.models  # noqa: E402,F401  (liga a auditoria)
from app.core import auditoria  # noqa: E402
from app.core.auditoria import AcaoAuditoria  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.models.aluno import Aluno, Matricula  # noqa: E402
from app.models.auditoria import Auditoria  # noqa: E402
from app.models.calendario import Afastamento  # noqa: E402
from app.models.ciclo import Ciclo  # noqa: E402
from app.models.enums import StatusCiclo  # noqa: E402
from app.models.operacao import Historico  # noqa: E402

PREFIXO_ANON = "anon-"


def _menos_anos(d: date, anos: int) -> date:
    try:
        return d.replace(year=d.year - anos)
    except ValueError:
        return d.replace(year=d.year - anos, day=28)


def _contar(db, q) -> int:
    return db.scalar(select(func.count()).select_from(q.subquery())) or 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Aplica prazos de retenção de dados pessoais.")
    ap.add_argument("--anos-ciclos", type=int, help="anonimiza ciclos encerrados há mais de N anos")
    ap.add_argument("--anos-auditoria", type=int, help="exclui trilha de auditoria com mais de M anos")
    ap.add_argument("--aplicar", action="store_true", help="grava (sem isto, só simula)")
    args = ap.parse_args()
    if args.anos_ciclos is None and args.anos_auditoria is None:
        ap.error("informe --anos-ciclos e/ou --anos-auditoria (prazos do inventário de dados)")
    for v in (args.anos_ciclos, args.anos_auditoria):
        if v is not None and v < 1:
            ap.error("prazos devem ser ≥ 1 ano")

    hoje = date.today()
    resumo: dict = {"script": "retencao", "aplicado": args.aplicar}

    with auditoria.contexto_script("retencao", operador=getpass.getuser()), SessionLocal() as db:
        if args.anos_ciclos is not None:
            corte = _menos_anos(hoje, args.anos_ciclos)
            ciclos = list(db.scalars(select(Ciclo.id).where(
                Ciclo.status == StatusCiclo.encerrado, Ciclo.data_fim < corte)).all())
            q_alunos = select(Aluno.id).where(
                Aluno.ciclo_id.in_(ciclos), ~Aluno.matricula.startswith(PREFIXO_ANON))
            q_hist = select(Historico.id).where(
                Historico.ciclo_id.in_(ciclos), Historico.matricula.is_not(None))
            n_alunos, n_hist = _contar(db, q_alunos), _contar(db, q_hist)
            resumo.update(anos_ciclos=args.anos_ciclos, corte_ciclos=corte.isoformat(),
                          ciclos=ciclos, alunos_anonimizados=n_alunos,
                          historico_anonimizado=n_hist)
            print(f"Ciclos encerrados antes de {corte:%d/%m/%Y}: {len(ciclos)} "
                  f"→ {n_alunos} aluno(s) e {n_hist} linha(s) de histórico a anonimizar.")
            if args.aplicar and ciclos:
                ids_alunos = select(Aluno.id).where(Aluno.ciclo_id.in_(ciclos))
                db.execute(update(Matricula).where(Matricula.aluno_id.in_(ids_alunos))
                           .values(motivo_interrupcao=None)
                           .execution_options(synchronize_session=False))
                db.execute(update(Afastamento).where(Afastamento.ciclo_id.in_(ciclos))
                           .values(motivo=None).execution_options(synchronize_session=False))
                db.execute(update(Aluno).where(Aluno.ciclo_id.in_(ciclos),
                                               ~Aluno.matricula.startswith(PREFIXO_ANON))
                           .values(nome=literal("Aluno anonimizado #") + cast(Aluno.id, String),
                                   email=None,
                                   matricula=literal(PREFIXO_ANON) + cast(Aluno.id, String))
                           .execution_options(synchronize_session=False))
                db.execute(update(Historico).where(Historico.ciclo_id.in_(ciclos),
                                                   Historico.matricula.is_not(None))
                           .values(aluno_nome=literal("Aluno anonimizado #") + cast(Historico.id, String),
                                   matricula=None)
                           .execution_options(synchronize_session=False))

        if args.anos_auditoria is not None:
            corte_a = datetime.combine(_menos_anos(hoje, args.anos_auditoria), datetime.min.time(),
                                       tzinfo=timezone.utc)
            q_aud = select(Auditoria.id).where(Auditoria.quando < corte_a)
            n_aud = _contar(db, q_aud)
            resumo.update(anos_auditoria=args.anos_auditoria, auditoria_excluida=n_aud)
            print(f"Trilha de auditoria anterior a {corte_a:%d/%m/%Y}: {n_aud} linha(s) a excluir.")
            if args.aplicar and n_aud:
                db.connection().execute(delete(Auditoria.__table__).where(
                    Auditoria.__table__.c.quando < corte_a))

        if args.aplicar:
            auditoria.registrar(db, AcaoAuditoria.SCRIPT, dados=resumo)
            db.commit()
            print("Aplicado.")
        else:
            db.rollback()
            print("Simulação — nada foi gravado. Use --aplicar para gravar.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
