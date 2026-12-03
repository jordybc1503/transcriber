# Transcriber — transcripciones locales de lo que suena en tu PC

Graba **el audio del sistema** (la otra parte de la llamada, videos…) **y tu
micrófono** en Windows, lo transcribe en WSL con **faster-whisper (GPU)** y te
deja consultarlo desde una **UI local** y desde **Claude vía MCP**. Todo privado,
nada sale de tu máquina.

## Flujo

1. **Grabar** (Windows): doble clic en `Grabar llamada.bat` (Escritorio) al
   empezar una llamada → ENTER en la consola para parar.
   Guarda `mic.wav` + `sys.wav` en `C:\Users\Jordi\Recordings\<fecha_hora>\`.
2. **Transcribir** (WSL, automático): el .bat lanza `transcribe_pending.sh` al
   terminar. Whisper `large-v3` en GPU (fallback CPU); `mic.wav` = **Yo**,
   `sys.wav` = **Otros**, segmentos intercalados por timestamp.
   Salida: `var/transcripts/<id>.{md,json}` + copia `transcripcion.md` junto al WAV.
3. **Consultar**:
   - UI: `./ui.sh` → http://127.0.0.1:8089 (listar, leer, buscar, transcribir).
   - Claude (MCP `transcriber`): `status`, `transcribe_pending`,
     `list_transcripts`, `get_transcript`, `search_transcripts`,
     `save_to_project` (archiva el .md en `~/code/projects/<p>/llamadas/`).
   - Fuentes extra: los `.md` de las carpetas en `TRANSCRIBER_EXTRA_DIRS`
     (`.env`) también se listan y buscan (hoy: `reactivacion-obras-paralizadas/llamadas`).

## Instalación

```bash
bash setup.sh
claude mcp add -s user transcriber -- \
  "$HOME/code/mcp/transcriber/.venv/bin/python" "$HOME/code/mcp/transcriber/server.py"
```

Lado Windows (ya desplegado): `windows/recorder.py` → `C:\Users\Jordi\Transcriber\`,
`windows/Grabar llamada.bat` → Escritorio. Requiere Python de Windows con
`pyaudiowpatch` (`python -m pip install --user pyaudiowpatch`).
**La fuente canónica es `windows/`** — si editas, re-copia a `C:\Users\Jordi\Transcriber\`.

## Config (env)

| Variable | Default | Qué hace |
|---|---|---|
| `TRANSCRIBER_MODEL` | `large-v3` | modelo whisper |
| `TRANSCRIBER_LANG` | *(vacío = autodetectar)* | forzar idioma, ej. `es` |
| `TRANSCRIBER_RECORDINGS_DIR` | `/mnt/c/Users/Jordi/Recordings` | dónde miran WSL/MCP/UI |
| `PORT` (ui.sh) | `8089` | puerto de la UI |

## Notas

- La transcripción usa el venv de `~/code/projects/audio-transcriber` (ya trae
  faster-whisper + libs CUDA). Gotcha heredado: hay que meter
  `site-packages/nvidia/*/lib` en `LD_LIBRARY_PATH` (lo hace `transcribe_pending.sh`).
- WASAPI loopback solo entrega audio mientras algo suena: la grabadora rellena
  los huecos con silencio alineando ambas pistas a reloj de pared.
- Storage = archivos (`var/transcripts/`). Si algún día hacen falta etiquetas o
  notas, se añade SQLite encima sin migrar nada.
- Grabar a terceros requiere su consentimiento — úsalo para tus propias llamadas.

## Usarlo en otra máquina (guía rápida)

Los paths del repo apuntan a la máquina original — al portarlo hay que ajustar:

1. **Windows (grabadora):** copia `windows/recorder.py` a `C:\Users\<tu-user>\Transcriber\`
   y `windows/Grabar llamada.bat` al Escritorio, editando en el .bat las dos rutas
   (`C:\Users\<tu-user>\...` y la ruta WSL de `transcribe_pending.sh`). Python de
   python.org (no Microsoft Store) + `python -m pip install --user pyaudiowpatch`.
2. **Venv de Whisper (WSL):** crea uno donde quieras e indícalo por env:
   ```bash
   python3 -m venv ~/.venvs/whisper
   ~/.venvs/whisper/bin/pip install faster-whisper nvidia-cublas-cu12 nvidia-cudnn-cu12
   # en tu shell profile:
   export TRANSCRIBER_WHISPER_VENV=~/.venvs/whisper
   ```
   Sin GPU NVIDIA también funciona (cae solo a CPU, más lento; usa un modelo
   más chico con `TRANSCRIBER_MODEL=medium` o `small`).
3. **Carpeta de grabaciones:** `export TRANSCRIBER_RECORDINGS_DIR=/mnt/c/Users/<tu-user>/Recordings`.
4. **MCP + UI:** `bash setup.sh` y registra el MCP con el comando que imprime.

## Modo HTTP compartido (un proceso para todas las sesiones de Claude)

Registrado como stdio, cada sesión de Claude Code arranca su propia copia. Para correr **un**
solo proceso compartido, arráncalo por HTTP y regístralo por URL:

```bash
MCP_TRANSPORT=streamable-http MCP_PORT=47403 .venv/bin/python server.py
claude mcp add -s user --transport http transcriber http://127.0.0.1:47403/mcp
```

Escucha solo en `127.0.0.1` y no guarda sesión, así que reiniciarlo no rompe las sesiones abiertas.
Sin `MCP_TRANSPORT` sigue en stdio, igual que antes.
