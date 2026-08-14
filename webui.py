#!/usr/bin/env python3
"""UI web local de gestión de transcripciones — http://127.0.0.1:8089

Lista grabaciones y transcripciones, permite leerlas, buscar y lanzar la
transcripción de lo pendiente. Solo escucha en 127.0.0.1 (privado).
Arrancar con ./ui.sh
"""
from __future__ import annotations

import json
import subprocess
import threading
import time

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

from server import BASE, RECORDINGS, _entries, _list, _pending, _resolve, _running, _search

app = FastAPI(title="Transcripciones")


def _watcher() -> None:
    """Vigilante: si hay grabaciones terminadas sin transcribir, lanza el worker.
    Red de seguridad por si el .bat de Windows no llegó a disparar la transcripción."""
    while True:
        try:
            if _pending() and not _running():
                subprocess.run(["bash", str(BASE / "transcribe_pending.sh")],
                               check=False, capture_output=True, timeout=30)
        except Exception:
            pass
        time.sleep(30)


@app.on_event("startup")
def _start_watcher() -> None:
    threading.Thread(target=_watcher, daemon=True).start()


@app.get("/api/status")
def api_status():
    return {
        "recordings_dir": str(RECORDINGS),
        "pending": _pending(),
        "running": _running(),
        "transcripts_count": len(_entries()),
    }


@app.get("/api/transcripts")
def api_transcripts():
    return _list(200)


@app.get("/api/transcripts/{tid}")
def api_transcript(tid: str):
    try:
        e = _resolve(tid)
    except ValueError as exc:
        raise HTTPException(404, str(exc))
    if e["json"]:
        doc = json.loads(e["json"].read_text(encoding="utf-8"))
        doc["source"] = e["source"]
        return doc
    return {"id": e["id"], "source": e["source"],
            "markdown": e["md"].read_text(encoding="utf-8")}


@app.get("/api/search")
def api_search(q: str = ""):
    if not q.strip():
        return []
    return _search(q, 200)


@app.post("/api/transcribe")
def api_transcribe():
    if _running():
        return JSONResponse({"launched": False, "reason": "ya hay una corriendo"})
    if not _pending():
        return JSONResponse({"launched": False, "reason": "nada pendiente"})
    subprocess.run(["bash", str(BASE / "transcribe_pending.sh")],
                   check=True, capture_output=True, timeout=30)
    return {"launched": True}


PAGE = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Transcripciones</title>
<style>
:root{color-scheme:dark;--bg:#0f1218;--card:#171c26;--line:#232a38;--tx:#e6e9ef;
--dim:#8b93a3;--acc:#6ea8fe;--me:#7ee0a3;--them:#f0b86e}
*{box-sizing:border-box}body{margin:0;font:14px/1.5 system-ui,sans-serif;
background:var(--bg);color:var(--tx)}
header{display:flex;gap:12px;align-items:center;padding:12px 16px;
border-bottom:1px solid var(--line);flex-wrap:wrap}
h1{font-size:16px;margin:0}#stat{color:var(--dim);font-size:12px}
input{background:var(--card);border:1px solid var(--line);color:var(--tx);
border-radius:8px;padding:8px 10px;min-width:240px;flex:1}
button{background:var(--acc);border:0;color:#08101f;font-weight:600;
border-radius:8px;padding:8px 12px;cursor:pointer}
button:disabled{opacity:.5;cursor:default}
main{display:grid;grid-template-columns:320px 1fr;gap:0;height:calc(100vh - 61px)}
#list{border-right:1px solid var(--line);overflow-y:auto}
.item{padding:10px 14px;border-bottom:1px solid var(--line);cursor:pointer}
.item:hover,.item.sel{background:var(--card)}
.item .id{font-weight:600}.item .sub{color:var(--dim);font-size:12px}
#detail{overflow-y:auto;padding:16px 20px}
.seg{margin:6px 0;display:flex;gap:8px}
.seg .t{color:var(--dim);font-size:12px;min-width:52px;padding-top:2px}
.seg .who{font-weight:700;min-width:46px}
.seg.me .who{color:var(--me)}.seg.them .who{color:var(--them)}
.empty{color:var(--dim);padding:40px;text-align:center}
mark{background:#3b4a6b;color:var(--tx);border-radius:3px;padding:0 2px}
@media(max-width:760px){main{grid-template-columns:1fr}#list{max-height:40vh}}
</style></head><body>
<header>
  <h1>🎙️ Transcripciones</h1>
  <input id="q" placeholder="Buscar en todas las transcripciones… (Enter)">
  <button id="go">Transcribir pendientes</button>
  <span id="stat">…</span>
</header>
<main>
  <div id="list"></div>
  <div id="detail"><div class="empty">Elige una transcripción o busca algo.</div></div>
</main>
<script>
const $=s=>document.querySelector(s);
const fmt=s=>{s=Math.floor(s||0);const m=Math.floor(s/60),h=Math.floor(m/60);
return h?`${h}:${String(m%60).padStart(2,0)}:${String(s%60).padStart(2,0)}`
:`${String(m).padStart(2,0)}:${String(s%60).padStart(2,0)}`};
async function j(u,o){const r=await fetch(u,o);if(!r.ok)throw new Error(await r.text());return r.json()}
async function refreshStatus(){try{const s=await j('/api/status');
$('#stat').textContent=`${s.transcripts_count} transcripciones · ${s.pending.length} pendientes`
+(s.running?` · ⏳ ${s.running.state||'transcribiendo…'}`:'');
$('#go').disabled=!!s.running||!s.pending.length;}catch(e){$('#stat').textContent='sin conexión'}}
async function loadList(){const items=await j('/api/transcripts');const L=$('#list');L.innerHTML='';
if(!items.length){L.innerHTML='<div class="empty">Aún no hay transcripciones.<br>Graba con «Grabar llamada» en Windows.</div>';return}
for(const it of items){const d=document.createElement('div');d.className='item';d.dataset.id=it.id;
const sub=it.segments!=null?`${fmt(it.duration_seconds)} · ${it.segments} segmentos`:'documento';
d.innerHTML=`<div class="id">${it.id}</div><div class="sub">${it.source||''} · ${sub}</div>`;
d.onclick=()=>open(it.id,d);L.appendChild(d)}}
const esc=t=>t.replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
async function open(id,el){document.querySelectorAll('.item.sel').forEach(x=>x.classList.remove('sel'));
if(el)el.classList.add('sel');const doc=await j('/api/transcripts/'+encodeURIComponent(id));
const D=$('#detail');
if(doc.markdown){D.innerHTML=`<h2>${doc.id}</h2><p style="color:var(--dim)">${doc.source||''}</p>
<pre style="white-space:pre-wrap;font:inherit">${esc(doc.markdown)}</pre>`;return}
D.innerHTML=`<h2>${doc.id}</h2>
<p style="color:var(--dim)">inicio ${doc.started_at||'?'} · ${fmt(doc.duration_seconds)} · ${doc.model||''} (${doc.device||''})</p>`;
if(!doc.segments.length){D.innerHTML+='<div class="empty">(sin voz detectada)</div>';return}
for(const s of doc.segments){const r=document.createElement('div');
r.className='seg '+(s.speaker==='Yo'?'me':'them');
r.innerHTML=`<span class="t">${fmt(s.start)}</span><span class="who">${s.speaker}</span><span>${s.text}</span>`;
D.appendChild(r)}}
async function search(){const q=$('#q').value.trim();if(!q)return;const hits=await j('/api/search?q='+encodeURIComponent(q));
const D=$('#detail');D.innerHTML=`<h2>Resultados: “${q}” (${hits.length})</h2>`;
if(!hits.length){D.innerHTML+='<div class="empty">Sin resultados.</div>';return}
const rx=new RegExp(q.replace(/[.*+?^${}()|[\\]\\\\]/g,'\\\\$&'),'ig');
for(const s of hits){const r=document.createElement('div');
r.className='seg '+(s.speaker==='Yo'?'me':'them');
const loc=s.start!=null?fmt(s.start):('L'+(s.line||'?'));
r.innerHTML=`<span class="t" style="min-width:150px">${s.id} · ${loc}</span>
<span class="who">${s.speaker||'·'}</span><span>${esc(s.text).replace(rx,m=>`<mark>${m}</mark>`)}</span>`;
r.style.cursor='pointer';r.onclick=()=>open(s.id,null);D.appendChild(r)}}
$('#q').addEventListener('keydown',e=>{if(e.key==='Enter')search()});
$('#go').onclick=async()=>{await j('/api/transcribe',{method:'POST'});refreshStatus()};
loadList();refreshStatus();setInterval(async()=>{await refreshStatus();},10000);
setInterval(loadList,30000);
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def index():
    return PAGE
