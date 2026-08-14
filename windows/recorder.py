#!/usr/bin/env python3
"""Grabadora local (Windows): audio del sistema + microfono.

Captura en paralelo:
  - sys.wav  -> lo que suena en el PC (WASAPI loopback: la otra parte de la
                llamada, videos, etc.)
  - mic.wav  -> tu microfono (lo que tu dices)

Uso:
  python recorder.py                 # graba hasta que pulses ENTER
  python recorder.py --seconds 5     # graba N segundos (para pruebas)

Salida: C:\\Users\\<user>\\Recordings\\AAAA-MM-DD_HH-MM-SS\\
  mic.wav + sys.wav + meta.json + DONE (marcador: grabacion completa)

Las dos pistas se alinean por reloj de pared rellenando huecos con silencio
(WASAPI loopback solo entrega datos mientras algo suena), de modo que la
transcripcion pueda intercalar "Yo" y "Otros" en el orden real.
"""
from __future__ import annotations

import argparse
import json
import queue
import sys
import threading
import time
import wave
from datetime import datetime
from pathlib import Path

import pyaudiowpatch as pyaudio

CHUNK = 1024          # frames por buffer de captura
WIDTH = 2             # int16
PAD_TOLERANCE = 0.25  # seg de deriva tolerada antes de insertar silencio
SILENCE_BLOCK = 1 << 20  # escribir silencios largos en bloques de 1MB

# La consola de Windows (cp850/cp1252) revienta con caracteres raros; line
# buffering para que se vea el progreso también a través de pipes (WSL interop).
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
except Exception:
    pass


class Track:
    """Una pista de captura que se escribe a WAV en streaming, alineada a reloj."""

    def __init__(self, name: str, device: dict, path: Path):
        self.name = name
        self.device = device
        self.rate = int(device["defaultSampleRate"])
        self.channels = max(1, int(device["maxInputChannels"]))
        self.path = path
        self.queue: queue.Queue[tuple[float, bytes] | None] = queue.Queue()
        self.stream = None
        self.writer: threading.Thread | None = None
        self.written = 0  # bytes de audio escritos
        self.t0 = 0.0

    @property
    def bytes_per_frame(self) -> int:
        return WIDTH * self.channels

    @property
    def bytes_per_sec(self) -> int:
        return self.rate * self.bytes_per_frame

    def _align(self, n: int) -> int:
        return max(0, (n // self.bytes_per_frame) * self.bytes_per_frame)

    def _callback(self, in_data, frame_count, time_info, status):
        self.queue.put((time.monotonic(), bytes(in_data)))
        return (None, pyaudio.paContinue)

    def start(self, pa: pyaudio.PyAudio, t0: float) -> None:
        self.t0 = t0
        self.stream = pa.open(
            format=pyaudio.paInt16,
            channels=self.channels,
            rate=self.rate,
            input=True,
            input_device_index=self.device["index"],
            frames_per_buffer=CHUNK,
            stream_callback=self._callback,
        )
        self.writer = threading.Thread(target=self._write_loop, daemon=True)
        self.writer.start()

    def _pad_to(self, wf: wave.Wave_write, target_bytes: int) -> None:
        while self.written < target_bytes:
            n = min(SILENCE_BLOCK, target_bytes - self.written)
            wf.writeframes(b"\x00" * n)
            self.written += n

    def _write_loop(self) -> None:
        with wave.open(str(self.path), "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(WIDTH)
            wf.setframerate(self.rate)
            while True:
                item = self.queue.get()
                if item is None:
                    break
                t, data = item
                # t ~ momento de llegada del chunk (su final)
                expected = self._align(
                    int((t - self.t0) * self.bytes_per_sec) - len(data)
                )
                if expected > self.written + int(PAD_TOLERANCE * self.bytes_per_sec):
                    self._pad_to(wf, expected)
                wf.writeframes(data)
                self.written += len(data)
            # igualar la duracion total al reloj de pared
            self._pad_to(wf, self._align(int((self.t_end - self.t0) * self.bytes_per_sec)))

    def stop(self, t_end: float) -> None:
        self.t_end = t_end
        if self.stream is not None:
            try:
                self.stream.stop_stream()
                self.stream.close()
            except Exception:
                pass
        self.queue.put(None)
        if self.writer is not None:
            self.writer.join(timeout=30)


def pick_devices(pa: pyaudio.PyAudio) -> tuple[dict | None, dict]:
    """Devuelve (microfono_default, loopback_de_los_altavoces_default)."""
    wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)

    speakers = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
    if not speakers.get("isLoopbackDevice"):
        for lb in pa.get_loopback_device_info_generator():
            if speakers["name"] in lb["name"]:
                speakers = lb
                break
        else:
            raise RuntimeError(
                "No encontre el dispositivo loopback de los altavoces por defecto. "
                "Revisa que haya un dispositivo de salida activo en Windows."
            )

    mic = None
    mic_index = wasapi.get("defaultInputDevice", -1)
    if mic_index is not None and mic_index >= 0:
        mic = pa.get_device_info_by_index(mic_index)
    return mic, speakers


def main() -> int:
    ap = argparse.ArgumentParser(description="Graba audio del sistema + microfono")
    ap.add_argument("--seconds", type=float, default=0,
                    help="grabar N segundos y parar solo (0 = hasta ENTER)")
    ap.add_argument("--out", default=str(Path.home() / "Recordings"),
                    help="carpeta raiz de grabaciones")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    folder = Path(args.out) / stamp
    folder.mkdir(parents=True, exist_ok=True)

    with pyaudio.PyAudio() as pa:
        mic_dev, spk_dev = pick_devices(pa)

        tracks: list[Track] = [Track("sys", spk_dev, folder / "sys.wav")]
        if mic_dev is not None:
            tracks.append(Track("mic", mic_dev, folder / "mic.wav"))
        else:
            print("AVISO: no hay microfono por defecto — grabo solo el sistema.")

        print("Dispositivos:")
        for tr in tracks:
            print(f"  [{tr.name}] {tr.device['name']}  ({tr.rate} Hz, {tr.channels} ch)")

        t0 = time.monotonic()
        started: list[Track] = []
        for tr in tracks:
            # Un dispositivo que falle (p.ej. mic bloqueado) no debe tumbar ni
            # colgar la grabacion entera: se avisa y se sigue con el resto.
            try:
                tr.start(pa, t0)
                started.append(tr)
            except Exception as exc:
                print(f"AVISO: no pude abrir [{tr.name}] ({exc}) — sigo sin esa pista.")
        tracks = started
        if not tracks:
            print("ERROR: ningun dispositivo de audio disponible.")
            return 1

        started_at = datetime.now()
        print(f"\n*** GRABANDO en {folder} ***")
        if args.seconds > 0:
            print(f"(prueba: {args.seconds:.0f} segundos)")
            time.sleep(args.seconds)
        else:
            print("Pulsa ENTER para PARAR la grabacion...")
            try:
                input()
            except (KeyboardInterrupt, EOFError):
                pass

        t_end = time.monotonic()
        for tr in tracks:
            tr.stop(t_end)

    duration = t_end - t0
    meta = {
        "started_at": started_at.isoformat(timespec="seconds"),
        "duration_seconds": round(duration, 1),
        "tracks": {
            tr.name: {
                "device": tr.device["name"],
                "rate": tr.rate,
                "channels": tr.channels,
                "bytes": tr.written,
            }
            for tr in tracks
        },
    }
    (folder / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False),
                                      encoding="utf-8")
    (folder / "DONE").write_text("ok", encoding="utf-8")

    mins, secs = divmod(int(duration), 60)
    print(f"\nGrabacion terminada: {mins:02d}:{secs:02d} -> {folder}")
    print("La transcripcion se lanzara automaticamente (o pidela desde Claude).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
