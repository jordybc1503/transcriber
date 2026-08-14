#!/usr/bin/env bash
# Crea el venv del MCP/UI e instala dependencias.
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -r requirements.txt
echo "OK. Registrar el MCP:"
echo "  claude mcp add -s user transcriber -- $PWD/.venv/bin/python $PWD/server.py"
