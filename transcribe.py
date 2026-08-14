#!/usr/bin/env python3
"""Transcribe grabaciones (mic.wav = "Yo", sys.wav = "Otros") con faster-whisper.

Corre con el venv de ~/code/projects/audio-transcriber (ya tiene faster-whisper
y las libs CUDA); usa transcribe_pending.sh, que exporta LD_LIBRARY_PATH.

Uso:
  transcribe.py --all              # todas las grabaciones pendientes
  transcribe.py <carpeta>          # una grabacion concreta

Salida por grabacion (id = nombre de la carpeta, ej. 2026-07-17_02-10-33):
  var/transcripts/<id>.md    -> transcripcion legible, hablantes intercalados
  var/transcripts/<id>.json  -> segmentos con timestamps (para busqueda/UI)
  <carpeta>/transcripcion.md -> copia visible desde Windows

Env: TRANSCRIBER_MODEL (default large-v3), TRANSCRIBER_LANG ("" = autodetectar),
     TRANSCRIBER_RECORDINGS_DIR (default /mnt/c/Users/Jordi/Recordings).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import wave
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
RECORDINGS = Path(os.environ.get("TRANSCRIBER_RECORDINGS_DIR",
                                 "/mnt/c/Users/Jordi/Recordings"))
TRANSCRIPTS = BASE / "var" / "transcripts"
LOCK = BASE / "var" / "running.json"

SPEAKERS = {"mic.wav": "Yo", "sys.wav": "Otros"}

_device_used: str | None = None


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def load_model(size: str):
    """Carga el modelo intentando GPU (con warmup real) y cayendo a CPU."""
    global _device_used
    from faster_whisper import WhisperModel

    attempts = [("cuda", "float16"), ("cpu", "int8")]
    last_exc: Exception | None = None
    for device, compute in attempts:
        try:
            model = WhisperModel(size, device=device, compute_type=compute)
            if device == "cuda":
                import numpy as np
                warmup = np.zeros(16000, dtype=np.float32)
                list(model.transcribe(warmup, language="es")[0])
            _device_used = device
            log(f"modelo {size} cargado en {device}")
            return model
        except Exception as exc:  # noqa: BLE001 — probamos el siguiente device
            last_exc = exc
            log(f"{device} fallo: {exc}")
    raise RuntimeError(f"no se pudo cargar el modelo {size}: {last_exc}")


def wav_seconds(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as wf:
            return wf.getnframes() / (wf.getframerate() or 1)
    except Exception:
        return 0.0


def fmt_ts(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def pending() -> list[Path]:
    if not RECORDINGS.is_dir():
        return []
    out = []
    for folder in sorted(RECORDINGS.iterdir()):
        if not folder.is_dir() or not (folder / "DONE").exists():
            continue
        if (TRANSCRIPTS / f"{folder.name}.json").exists():
            continue
        out.append(folder)
    return out


def write_lock(state: dict) -> None:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    tmp = LOCK.with_suffix(".tmp")
    tmp.write_text(json.dumps({"pid": os.getpid(), **state}, ensure_ascii=False))
    tmp.replace(LOCK)


def other_instance_running() -> bool:
    try:
        info = json.loads(LOCK.read_text())
        os.kill(int(info["pid"]), 0)
        return int(info["pid"]) != os.getpid()
    except Exception:
        return False


def transcribe_folder(model, model_size: str, folder: Path, language: str) -> dict:
    meta = {}
    meta_path = folder / "meta.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    segments: list[dict] = []
    languages: dict[str, str] = {}
    for fname, speaker in SPEAKERS.items():
        track = folder / fname
        if not track.exists() or wav_seconds(track) < 0.5:
            continue
        log(f"  transcribiendo {fname} ({wav_seconds(track):.0f}s)...")
        gen, info = model.transcribe(
            str(track),
            language=language or None,
            vad_filter=True,
        )
        languages[speaker] = info.language
        for s in gen:
            text = s.text.strip()
            if text:
                segments.append({
                    "start": round(s.start, 2),
                    "end": round(s.end, 2),
                    "speaker": speaker,
                    "text": text,
                })
    segments.sort(key=lambda s: s["start"])

    started_at = meta.get("started_at") or folder.name
    duration = meta.get("duration_seconds") or max(
        (s["end"] for s in segments), default=0.0
    )

    lines = [
        f"# Grabación {folder.name}",
        "",
        f"- inicio: {started_at}",
        f"- duración: {fmt_ts(duration)}",
        f"- modelo: {model_size} ({_device_used}) · idioma: "
        + (", ".join(f"{k}={v}" for k, v in languages.items()) or "n/a"),
        f"- origen: {folder}",
        "",
    ]
    if segments:
        lines += [f"[{fmt_ts(s['start'])}] {s['speaker']}: {s['text']}" for s in segments]
    else:
        lines.append("(sin voz detectada)")
    md = "\n".join(lines) + "\n"

    doc = {
        "id": folder.name,
        "started_at": started_at,
        "duration_seconds": duration,
        "model": model_size,
        "device": _device_used,
        "languages": languages,
        "source": str(folder),
        "segments": segments,
    }

    TRANSCRIPTS.mkdir(parents=True, exist_ok=True)
    (TRANSCRIPTS / f"{folder.name}.md").write_text(md, encoding="utf-8")
    (TRANSCRIPTS / f"{folder.name}.json").write_text(
        json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    try:  # copia visible desde Windows, best-effort
        (folder / "transcripcion.md").write_text(md, encoding="utf-8")
    except Exception:
        pass
    return doc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="*", help="carpetas de grabacion concretas")
    ap.add_argument("--all", action="store_true", help="todas las pendientes")
    ap.add_argument("--model", default=os.environ.get("TRANSCRIBER_MODEL", "large-v3"))
    ap.add_argument("--language", default=os.environ.get("TRANSCRIBER_LANG", ""))
    args = ap.parse_args()

    if other_instance_running():
        log("ya hay una transcripción corriendo; salgo.")
        return 0

    targets = [Path(f) for f in args.folders]
    if args.all:
        targets += pending()
    targets = [t for t in targets if t.is_dir()]
    if not targets:
        log("nada pendiente de transcribir.")
        return 0

    write_lock({"state": "cargando modelo", "queue": [t.name for t in targets]})
    try:
        model = load_model(args.model)
        done = []
        for folder in targets:
            write_lock({"state": f"transcribiendo {folder.name}",
                        "queue": [t.name for t in targets],
                        "done": done})
            log(f"grabación {folder.name}:")
            doc = transcribe_folder(model, args.model, folder, args.language)
            done.append(folder.name)
            log(f"  -> {len(doc['segments'])} segmentos, {fmt_ts(doc['duration_seconds'])}")
        log(f"terminado: {len(done)} transcripción(es).")
        return 0
    finally:
        LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
