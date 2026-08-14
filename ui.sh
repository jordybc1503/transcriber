#!/usr/bin/env bash
# Arranca la UI de gestión en http://127.0.0.1:8089 (PORT= para cambiar).
set -euo pipefail
cd "$(dirname "$0")"
exec .venv/bin/uvicorn webui:app --host 127.0.0.1 --port "${PORT:-8089}"
