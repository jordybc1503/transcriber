#!/usr/bin/env bash
# Lanza la transcripción de grabaciones pendientes en segundo plano (idempotente:
# si ya hay una corriendo, transcribe.py sale solo). Lo llama el .bat de Windows
# al terminar una grabación, la UI web y el tool MCP transcribe_pending.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p var/log var/transcripts

# Asegura la UI (127.0.0.1:8089): si no está corriendo, la levanta. Así grabar
# desde el .bat también deja la UI (y su vigilante) disponibles. El subshell
# ( ... & ) desliga por completo el hijo del shell actual (no retiene su tubería).
# OJO: no usar /dev/tcp para sondear el puerto — en WSL2 conectar a un puerto
# localhost cerrado se cuelga en vez de rechazar. lsof es instantáneo.
if ! lsof -i :8089 -sTCP:LISTEN -t >/dev/null 2>&1; then
  ( setsid ./ui.sh >> var/log/ui.log 2>&1 < /dev/null & )
fi

# Venv con faster-whisper (+ libs CUDA pip). Override: TRANSCRIBER_WHISPER_VENV.
VENV="${TRANSCRIBER_WHISPER_VENV:-$HOME/code/projects/audio-transcriber/.venv}"
# Libs CUDA instaladas vía pip — sin esto, cuda falla recién EN inferencia.
NVIDIA_LIBS="$(find "$VENV"/lib/python*/site-packages/nvidia -maxdepth 2 -type d -name lib 2>/dev/null | tr '\n' ':')"
export LD_LIBRARY_PATH="${NVIDIA_LIBS}${LD_LIBRARY_PATH:-}"

( setsid "$VENV/bin/python" transcribe.py --all "$@" \
    >> var/log/transcribe.log 2>&1 < /dev/null & )
echo "transcripción lanzada en segundo plano (log: var/log/transcribe.log)"
