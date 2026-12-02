#!/bin/sh
# Entrypoint da imagem — ver docs/IMPLANTACAO.md.
#
#   sem argumentos  → sobe a aplicação (uvicorn)
#   com argumentos  → executa o comando (ex.: python scripts/criar_usuario.py ...)
#
# MIGRAR_NA_SUBIDA=1 aplica as migrations (alembic upgrade head) antes de subir. O padrão
# é 0: em produção a migration é um passo explícito da implantação (com backup antes).
set -eu

if [ "$#" -gt 0 ]; then
  exec "$@"
fi

if [ "${MIGRAR_NA_SUBIDA:-0}" = "1" ]; then
  echo "entrypoint: aplicando migrations (alembic upgrade head)"
  alembic upgrade head
fi

# --proxy-headers + FORWARDED_ALLOW_IPS: o IP gravado na auditoria (item 7.4) é o do
# cliente real, não o do proxy reverso. Informe o IP/rede do proxy da SETIC.
# --no-access-log: o log de acesso é o da aplicação (JSON, com o usuário) — ver app/core/logs.py.
exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORTA:-8000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --proxy-headers \
  --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}" \
  --no-server-header \
  --no-access-log
