# syntax=docker/dockerfile:1
# =============================================================================
#  Sistema de Gestão de Estágios — Fonoaudiologia UFCSPA
#  Imagem de produção — Nota Técnica Nº 02/2026 (SETIC), item 7.3
#
#  Construir SEMPRE com tag de versão imutável (nunca "latest"):
#      docker/construir_imagem.sh            # lê a versão de app/__init__.py
#  Guia completo: docs/IMPLANTACAO.md
# =============================================================================

# Imagem base: Alpine (musl). Escolhida pela varredura do item 7.5 — em 2026-12-02 o Trivy
# apontou 53 vulnerabilidades ALTAS sem correção publicada na base Debian slim (util-linux,
# openssl, ncurses, perl…) e ZERO na Alpine; a imagem também cai de 292 MB para 185 MB.
# A suíte de testes passa com as mesmas dependências travadas sobre musl.
# Para builds de release, fixe também o DIGEST:
#   (já fixado abaixo; para atualizar a base: docker buildx imagetools inspect python:3.13-alpine3.22)
ARG PYTHON_IMAGE=python:3.13-alpine3.22@sha256:e81548ac35b07a3bd4805f275107592ef458b1e893c0e04d45aedaa19416cca5

# ---------- estágio 1: dependências (versões exatas + hashes) ----------
FROM ${PYTHON_IMAGE} AS dependencias
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY requirements.txt /tmp/requirements.txt
# --require-hashes: um pacote adulterado no índice não entra na imagem.
RUN /opt/venv/bin/pip install --require-hashes --no-deps -r /tmp/requirements.txt

# ---------- estágio 2: execução ----------
FROM ${PYTHON_IMAGE}
ARG VERSAO=desconhecida
LABEL org.opencontainers.image.title="gestao-estagios-fono" \
      org.opencontainers.image.description="Gestão de Estágios — Fonoaudiologia UFCSPA" \
      org.opencontainers.image.version="${VERSAO}" \
      org.opencontainers.image.vendor="UFCSPA — Curso de Fonoaudiologia"

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=prod \
    PORTA=8000

# Correções de segurança do sistema-base (reduz achados na varredura do item 7.5).
RUN apk upgrade --no-cache

# Usuário sem privilégio. O código pertence ao root e é só-leitura para a aplicação.
RUN addgroup -S -g 10001 app \
 && adduser -S -D -H -u 10001 -G app -s /sbin/nologin app

WORKDIR /app
COPY --from=dependencias /opt/venv /opt/venv
COPY alembic.ini ./alembic.ini
COPY alembic ./alembic
COPY app ./app
COPY scripts ./scripts
COPY docker/entrypoint.sh /usr/local/bin/entrypoint
RUN chmod 0755 /usr/local/bin/entrypoint \
 && python -m compileall -q /app/app \
 && echo "pip/setuptools não são usados em execução e traziam CVEs vendorizadas (urllib3, msgpack)" \
 && /opt/venv/bin/python -m pip uninstall -y -q pip setuptools \
 && /usr/local/bin/python -m pip uninstall -y -q pip setuptools \
 && rm -rf /usr/local/lib/python3.*/ensurepip

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,sys,urllib.request; sys.exit(0 if urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORTA\",\"8000\")}/health', timeout=4).status == 200 else 1)"

ENTRYPOINT ["entrypoint"]
