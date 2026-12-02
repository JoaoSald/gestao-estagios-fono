#!/bin/sh
# Constrói a imagem com a tag IMUTÁVEL da versão (Nota Técnica 02/2026, item 7.3.1).
#
#   docker/construir_imagem.sh                       # tag = versão de app/__init__.py
#   REGISTRO=registro.ufcspa.edu.br/setic docker/construir_imagem.sh
#   PYTHON_IMAGE=python:3.13-alpine3.22@sha256:... docker/construir_imagem.sh
#   PLATAFORMA=linux/arm64 docker/construir_imagem.sh  # padrão: linux/amd64 (servidor x86)
#
# Recusa construir se a tag já existir localmente (tag não se reaproveita: versão nova =
# número novo em app/__init__.py + CHANGELOG.md).
set -eu
cd "$(dirname "$0")/.."

VERSAO=$(python3 -c "import re;print(re.search(r'__version__ = \"([^\"]+)\"', open('app/__init__.py').read()).group(1))")
NOME="${REGISTRO:+$REGISTRO/}gestao-estagios-fono"
IMAGEM="$NOME:$VERSAO"

case "$VERSAO" in
  latest|"") echo "versão inválida: '$VERSAO'"; exit 1 ;;
esac
if ! grep -q "## \[$VERSAO\]" CHANGELOG.md; then
  echo "CHANGELOG.md não tem a seção [$VERSAO]. Registre as alterações antes de construir."; exit 1
fi
if docker image inspect "$IMAGEM" >/dev/null 2>&1; then
  echo "A imagem $IMAGEM já existe. Tag é imutável: suba a versão em app/__init__.py."; exit 1
fi

# Padrão amd64: o servidor da SETIC é x86. Num Mac Apple Silicon o build roda emulado
# (mais lento) — a imagem arm64 que sairia sem isto NÃO roda no servidor.
PLATAFORMA="${PLATAFORMA:-linux/amd64}"

docker build \
  --platform "$PLATAFORMA" \
  --build-arg VERSAO="$VERSAO" \
  ${PYTHON_IMAGE:+--build-arg PYTHON_IMAGE="$PYTHON_IMAGE"} \
  -t "$IMAGEM" .

echo
echo "Imagem construída: $IMAGEM ($PLATAFORMA)"
echo "Próximos passos:"
echo "  trivy image --severity CRITICAL,HIGH $IMAGEM      # varredura (item 7.5)"
echo "  docker push $IMAGEM                                # registro indicado pela SETIC"
