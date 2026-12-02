#!/bin/sh
# Roda a suíte de testes DENTRO do Docker — não precisa de Python nem Postgres na máquina
# (pensado para Windows). Usa um banco SEPARADO (estagios_teste) no mesmo Postgres do
# compose local, para não interferir nos dados de teste manual.
#
#   docker compose -f docker/compose.local.yml --profile testes run --rm testes
#   docker compose -f docker/compose.local.yml --profile testes run --rm testes tests/test_conformidade.py -v
set -eu

# Cópia de trabalho (o projeto vem montado só-leitura em /src).
rm -rf /w && cp -r /src /w && cd /w && rm -rf .venv venv .env

echo ">> instalando dependências (versões travadas com hash)"
pip install -q --root-user-action=ignore --require-hashes -r requirements.txt -r requirements-dev.txt

echo ">> preparando o banco de teste"
python - <<'PY'
import os, re
from sqlalchemy import create_engine, text
url = os.environ["DATABASE_URL"]
admin = re.sub(r"/[^/]+$", "/postgres", url)
nome = url.rsplit("/", 1)[1]
e = create_engine(admin, isolation_level="AUTOCOMMIT")
with e.connect() as c:
    if not c.execute(text("select 1 from pg_database where datname=:n"), {"n": nome}).scalar():
        c.execute(text(f'create database "{nome}"'))
        print(f"   banco {nome} criado")
PY
alembic upgrade head
python scripts/seed.py > /dev/null && echo "   seed aplicado"

echo ">> rodando os testes"
exec python -m pytest -q -p no:cacheprovider "$@"
