#!/usr/bin/env python3
"""Transcriber MCP (stdio) — consulta y gestiona transcripciones locales.

Fuentes:
  1. Grabaciones propias (var/transcripts/, generadas por transcribe.py con
     hablantes Yo/Otros y timestamps).
  2. Carpetas extra de proyectos (TRANSCRIBER_EXTRA_DIRS en .env, separadas
     por ":" o ","): cualquier .md ahí cuenta como transcripción/documento,
     p.ej. ~/code/projects/reactivacion-obras-paralizadas/llamadas/.

Tools: status, transcribe_pending, list_transcripts, get_transcript,
search_transcripts, save_to_project (archiva una grabación en un proyecto).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")

RECORDINGS = Path(os.environ.get("TRANSCRIBER_RECORDINGS_DIR",
                                 "/mnt/c/Users/Jordi/Recordings"))
TRANSCRIPTS = BASE / "var" / "transcripts"
LOCK = BASE / "var" / "running.json"
PROJECTS_BASE = Path(os.environ.get("TRANSCRIBER_PROJECTS_BASE",
                                    str(Path.home() / "code" / "projects")))
EXTRA_DIRS = [Path(os.path.expanduser(p.strip()))
              for p in re.split(r"[:,]", os.environ.get("TRANSCRIBER_EXTRA_DIRS", ""))
              if p.strip()]

mcp = FastMCP("transcriber")


def _dump(obj: object) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)


def _pending() -> list[str]:
    if not RECORDINGS.is_dir():
        return []
    return [
        f.name for f in sorted(RECORDINGS.iterdir())
        if f.is_dir() and (f / "DONE").exists()
        and not (TRANSCRIPTS / f"{f.name}.json").exists()
    ]


def _running() -> dict | None:
    try:
        info = json.loads(LOCK.read_text())
        os.kill(int(info["pid"]), 0)  # ¿sigue vivo?
        return info
    except Exception:
        return None


def _entries() -> list[dict]:
    """Todas las transcripciones conocidas, más recientes primero."""
    out: list[dict] = []
    if TRANSCRIPTS.is_dir():
        for p in TRANSCRIPTS.glob("*.json"):
            out.append({"id": p.stem, "source": "grabaciones",
                        "md": p.with_suffix(".md"), "json": p,
                        "mtime": p.stat().st_mtime})
    for d in EXTRA_DIRS:
        if not d.is_dir():
            continue
        label = f"{d.parent.name}/{d.name}"
        for p in sorted(d.rglob("*.md")):
            if p.name.upper().startswith("README"):
                continue
            out.append({"id": p.stem, "source": label, "md": p, "json": None,
                        "mtime": p.stat().st_mtime})
    out.sort(key=lambda e: e["mtime"], reverse=True)
    return out


def _resolve(transcript_id: str) -> dict:
    entries = _entries()
    exact = [e for e in entries if e["id"] == transcript_id]
    if exact:
        # una grabación archivada en un proyecto comparte id: preferir el original
        grab = [e for e in exact if e["source"] == "grabaciones"]
        return (grab or exact)[0]
    matches = [e for e in entries if transcript_id in e["id"]]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise ValueError(f"no hay transcripción que matchee '{transcript_id}'. "
                         "Usa list_transcripts para ver los ids.")
    raise ValueError(f"'{transcript_id}' es ambiguo: "
                     + ", ".join(f"{e['id']} ({e['source']})" for e in matches[:10]))


def _md_preview(path: Path, lines: int = 2) -> str:
    try:
        body = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.lstrip().startswith("#")]
        return " / ".join(body[:lines])[:200]
    except Exception:
        return ""


def _list(limit: int = 20) -> list[dict]:
    out = []
    for e in _entries()[: max(1, min(200, limit))]:
        row: dict = {"id": e["id"], "source": e["source"]}
        if e["json"]:
            try:
                doc = json.loads(e["json"].read_text(encoding="utf-8"))
                row.update({
                    "started_at": doc.get("started_at"),
                    "duration_seconds": doc.get("duration_seconds"),
                    "languages": doc.get("languages"),
                    "segments": len(doc.get("segments", [])),
                    "preview": " / ".join(f"{s['speaker']}: {s['text']}"
                                          for s in doc.get("segments", [])[:2])[:200],
                })
            except Exception:
                continue
        else:
            row["preview"] = _md_preview(e["md"])
        out.append(row)
    return out


def _search(query: str, limit: int = 20) -> list[dict]:
    q = query.lower().strip()
    if not q:
        raise ValueError("query vacío")
    hits: list[dict] = []
    for e in _entries():
        if e["json"]:
            try:
                doc = json.loads(e["json"].read_text(encoding="utf-8"))
            except Exception:
                continue
            for s in doc.get("segments", []):
                if q in s["text"].lower():
                    hits.append({"id": e["id"], "source": e["source"],
                                 "start": s["start"], "speaker": s["speaker"],
                                 "text": s["text"]})
        else:
            try:
                text = e["md"].read_text(encoding="utf-8")
            except Exception:
                continue
            for n, ln in enumerate(text.splitlines(), 1):
                if q in ln.lower():
                    hits.append({"id": e["id"], "source": e["source"],
                                 "line": n, "text": ln.strip()})
        if len(hits) >= max(1, min(200, limit)):
            break
    return hits[: max(1, min(200, limit))]


@mcp.tool()
def status() -> str:
    """Estado: grabaciones pendientes de transcribir, transcripción en curso,
    total de transcripciones y carpetas de proyecto vigiladas."""
    return _dump({
        "recordings_dir": str(RECORDINGS),
        "recordings_dir_ok": RECORDINGS.is_dir(),
        "pending": _pending(),
        "running": _running(),
        "transcripts_count": len(_entries()),
        "extra_dirs": {str(d): d.is_dir() for d in EXTRA_DIRS},
    })


@mcp.tool()
def transcribe_pending() -> str:
    """Lanza en segundo plano la transcripción de todas las grabaciones pendientes.
    Vuelve enseguida; consulta el avance con status()."""
    pend = _pending()
    if _running():
        return _dump({"launched": False, "reason": "ya hay una transcripción corriendo",
                      "running": _running()})
    if not pend:
        return _dump({"launched": False, "reason": "no hay grabaciones pendientes"})
    subprocess.run(["bash", str(BASE / "transcribe_pending.sh")],
                   check=True, capture_output=True, timeout=30)
    return _dump({"launched": True, "queued": pend})


@mcp.tool()
def list_transcripts(limit: int = 20) -> str:
    """Lista transcripciones de todas las fuentes (grabaciones propias y carpetas
    de proyectos), más recientes primero, con preview."""
    return _dump(_list(limit))


@mcp.tool()
def get_transcript(transcript_id: str, as_json: bool = False) -> str:
    """Devuelve una transcripción completa por id (acepta id parcial si es único).
    Por defecto el markdown; as_json=True para segmentos con timestamps (solo
    grabaciones propias)."""
    e = _resolve(transcript_id)
    if as_json and e["json"]:
        return e["json"].read_text(encoding="utf-8")
    return e["md"].read_text(encoding="utf-8")


@mcp.tool()
def search_transcripts(query: str, limit: int = 20) -> str:
    """Busca texto en todas las transcripciones (grabaciones + proyectos).
    Devuelve id, fuente y el segmento/línea que matchea."""
    return _dump(_search(query, limit))


@mcp.tool()
def save_to_project(transcript_id: str,
                    project: str = "reactivacion-obras-paralizadas",
                    subdir: str = "llamadas") -> str:
    """Archiva el .md de una transcripción en la carpeta de un proyecto
    (~/code/projects/<project>/<subdir>/), creándola si hace falta. `project`
    también acepta una ruta absoluta."""
    e = _resolve(transcript_id)
    root = Path(project) if project.startswith(("/", "~")) else PROJECTS_BASE / project
    root = Path(os.path.expanduser(str(root))).resolve()
    if not root.is_dir():
        raise ValueError(f"no existe el proyecto {root}")
    dest_dir = root / subdir
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{e['id']}.md"
    replaced = dest.exists()
    shutil.copyfile(e["md"], dest)
    return _dump({"saved": str(dest), "replaced": replaced})


if __name__ == "__main__":
    # stdio by default (one process per client). MCP_TRANSPORT=streamable-http runs ONE server
    # shared by every Claude session, on 127.0.0.1:MCP_PORT, stateless (survives restarts).
    transport = os.environ.get("MCP_TRANSPORT", "stdio")
    if transport != "stdio":
        mcp.settings.port = int(os.environ.get("MCP_PORT", mcp.settings.port))
        mcp.settings.stateless_http = True
    mcp.run(transport=transport)
