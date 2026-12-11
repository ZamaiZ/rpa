#!/bin/sh
# Equivalente Linux do mega-rpa.ps1. Fora do Docker use o venv do projeto:
#   ./mega-rpa.sh doctor
# No container: docker compose exec robo python -m mega_rpa doctor
set -e
cd "$(dirname "$0")"
PYTHON="${PYTHON:-.venv/bin/python}"
[ -x "$PYTHON" ] || PYTHON=python3
PYTHONUTF8=1 PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}" \
PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-.local/ms-playwright}" \
exec "$PYTHON" -X utf8 -m mega_rpa "$@"
