# 📖 Manual — Transcriptor de llamadas local

Graba lo que suena en tu PC + tu micrófono, lo transcribe con IA en tu propia
GPU y te deja consultarlo desde una web local o preguntándole a Claude.
**Nada sale de tu máquina.**

## Uso diario (3 pasos)

1. Al empezar una llamada/reunión: doble clic en **`Grabar llamada.bat`**
   (Escritorio de Windows).
2. Al terminar: pulsa **ENTER** en la ventana negra.
3. Listo. La transcripción se genera sola en ~1 minuto (más si la llamada fue
   larga). La lees en **http://127.0.0.1:8089** o le preguntas a Claude.

## ¿Dónde se guarda cada cosa?

| Qué | Dónde | Notas |
|---|---|---|
| **Audios grabados** (`mic.wav` + `sys.wav`) | `C:\Users\Jordi\Recordings\<fecha_hora>\` | `mic` = tu voz, `sys` = lo que sonaba (la otra persona) |
| **Transcripción** (legible + datos) | WSL: `~/code/mcp/transcriber/var/transcripts/<id>.md` y `.json` | el `.json` lleva timestamps y hablante (Yo/Otros) |
| **Copia de la transcripción** | `transcripcion.md` dentro de la carpeta de la grabación | para verla desde Windows sin abrir nada |
| Logs (si algo falla) | `~/code/mcp/transcriber/var/log/` y `C:\Users\Jordi\Transcriber\bat.log` | |

**Los WAV no se borran solos.** Una llamada de 1 hora ocupa ~1,4 GB (las dos
pistas). Cuando una grabación ya tiene su transcripción, puedes borrar su
carpeta de `Recordings` sin miedo — la transcripción vive aparte en WSL.

## ¿Qué corre y cuándo? (tu pregunta del puerto 8089)

- **Grabadora**: solo existe mientras la ventana del .bat está abierta. Cero
  consumo el resto del tiempo.
- **Transcripción**: se lanza al parar la grabación, usa la GPU unos
  segundos/minutos y termina. No queda nada corriendo.
- **UI (puerto 8089)**: se **enciende sola cuando grabas** (el .bat la levanta
  si no está) y también puedes arrancarla a mano:
  `cd ~/code/mcp/transcriber && ./ui.sh`. Queda corriendo hasta que apagues el
  PC / WSL — consume casi nada (es una página local) y trae el **vigilante**
  que transcribe cualquier grabación pendiente aunque cierres la ventana del
  .bat. Solo escucha en `127.0.0.1`: nadie más puede verla, ni desde tu red.
- **MCP `transcriber`**: lo arranca Claude Code solo cuando le preguntas algo;
  no es un servicio, no usa puertos.
- Tras **reiniciar el PC**: no hay nada corriendo (ni UI ni nada). Todo vuelve
  a la vida solo con la próxima grabación.

## Preguntarle a Claude (MCP)

Frases que ya funcionan en cualquier sesión:

- *"lista mis transcripciones"* → `list_transcripts`
- *"enséñame la transcripción de ayer"* → `get_transcript`
- *"¿en qué llamada hablamos de presupuesto?"* → `search_transcripts`
- *"transcribe lo pendiente"* → `transcribe_pending`
- *"¿estado del transcriptor?"* → `status`
- *"guarda la transcripción de hoy en el proyecto reactivacion"* → `save_to_project`
  (copia el `.md` a `~/code/projects/<proyecto>/llamadas/`)

**Carpetas de proyecto**: el MCP y la UI también leen y buscan en las carpetas
listadas en `.env` → `TRANSCRIBER_EXTRA_DIRS` (hoy:
`~/code/projects/reactivacion-obras-paralizadas/llamadas/`). Cualquier `.md`
que dejes ahí (transcripciones de WhatsApp, Meet, notas de llamada) entra en
las búsquedas. Para vigilar otro proyecto, añade su carpeta a esa variable
separada por `:`.

## Configuración (opcional, variables de entorno)

| Variable | Default | Qué hace |
|---|---|---|
| `TRANSCRIBER_MODEL` | `large-v3` | modelo whisper (más pequeño = más rápido, menos preciso) |
| `TRANSCRIBER_LANG` | *(auto)* | forzar idioma, ej. `es` |
| `PORT` (para `ui.sh`) | `8089` | puerto de la UI |

## Si algo no va

| Síntoma | Solución |
|---|---|
| La UI no abre | `cd ~/code/mcp/transcriber && ./ui.sh` (o simplemente graba algo) |
| No aparece la transcripción | dile a Claude *"transcribe lo pendiente"* o botón «Transcribir pendientes» en la UI; mira `var/log/transcribe.log` |
| Pista `mic` vacía | tecla de mute del micro del portátil (LED encendido = muteado) |
| Pista `sys` vacía | el audio salía por otro dispositivo (¿auriculares nuevos?); avisa a Claude para ajustar el endpoint |
| Grabadora da error de Python | debe usar el Python de python.org (`C:\...\Programs\Python\Python312`), no el de la Microsoft Store — el .bat ya apunta al bueno |

## Privacidad

Grabar a otras personas requiere su consentimiento. Úsalo para tus propias
llamadas y avisa a los participantes.
