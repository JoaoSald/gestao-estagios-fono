"""Exporta TODOS os dados do sistema para um .zip de CSVs (um por tabela)."""
import argparse
import csv
import getpass
import io
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.models  # noqa: E402,F401  (todas as tabelas no metadata + liga a auditoria)
from app import __version__  # noqa: E402
from app.core import auditoria  # noqa: E402
from app.core.auditoria import AcaoAuditoria  # noqa: E402
from app.core.database import Base, SessionLocal  # noqa: E402

COLUNAS_OMITIDAS = {("usuarios", "senha_hash")}


def _celula(v):
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, default=str)
    if hasattr(v, "value"):
        return v.value
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def main() -> int:
    ap = argparse.ArgumentParser(description="Exporta todas as tabelas para um .zip de CSVs.")
    ap.add_argument("destino", help="caminho do .zip a gerar")
    args = ap.parse_args()
    destino = Path(args.destino)
    if destino.exists():
        print(f"Já existe: {destino} (não sobrescrevo).", file=sys.stderr)
        return 1

    contagens: dict[str, int] = {}
    with auditoria.contexto_script("exportar_dados", operador=getpass.getuser()), \
            SessionLocal() as db, zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as zf:
        for tabela in Base.metadata.sorted_tables:
            cols = [c for c in tabela.columns if (tabela.name, c.name) not in COLUNAS_OMITIDAS]
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow([c.name for c in cols])
            n = 0
            for linha in db.execute(select(*cols).order_by(*tabela.primary_key.columns)):
                w.writerow([_celula(v) for v in linha])
                n += 1
            zf.writestr(f"{tabela.name}.csv", buf.getvalue().encode("utf-8-sig"))
            contagens[tabela.name] = n
        zf.writestr("LEIA-ME.txt", (
            "Exportação do Sistema de Gestão de Estágios — Fonoaudiologia UFCSPA\n"
            f"Versão da aplicação: {__version__}\n"
            f"Gerado em (UTC): {datetime.now(timezone.utc).isoformat()}\n"
            "Um CSV por tabela (UTF-8 com BOM, separador vírgula). Hash de senha omitido.\n"
            "CONTÉM DADOS PESSOAIS — tratar conforme a LGPD (Lei nº 13.709/2018).\n"
            "Dicionário de dados: docs/modelagem_dados/ e docs/INVENTARIO_DADOS_PESSOAIS.md.\n"
        ))
        auditoria.registrar(db, AcaoAuditoria.SCRIPT, dados={
            "script": "exportar_dados", "arquivo": destino.name, "linhas": contagens,
        })
        db.commit()

    print(f"Exportado: {destino}")
    for nome, n in contagens.items():
        print(f"   - {nome:28s} {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
