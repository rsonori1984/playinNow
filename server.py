"""Servidor local para integração com o OBS.

Endpoints (padrão http://127.0.0.1:8765):
  /          ou /overlay  -> página para usar como Browser Source
  /api/now                -> JSON com a faixa atual
  /cover                  -> imagem da capa
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

from providers import Track, make_provider

HERE = Path(__file__).parent


class State:
    """Última faixa lida, compartilhada entre o poller e o servidor HTTP."""

    def __init__(self, text_file: Optional[str] = None) -> None:
        self._lock = threading.Lock()
        self._track: Optional[Track] = None
        self._id = ""
        self._text_file = Path(text_file) if text_file else None
        self._last_text = None

    def update(self, t: Optional[Track]) -> None:
        with self._lock:
            self._track = t
            if t is None:
                self._id = ""
            else:
                h = hashlib.md5(
                    f"{t.title}|{t.artist}|{t.album}".encode()
                    + (hashlib.md5(t.art).digest() if t.art else b"")
                )
                self._id = h.hexdigest()[:12]
        self._write_text(t)

    def _write_text(self, t: Optional[Track]) -> None:
        if not self._text_file:
            return
        text = f"{t.artist} - {t.title}" if t and t.playing else ""
        if text != self._last_text:
            self._last_text = text
            try:
                self._text_file.write_text(text, encoding="utf-8")
            except OSError:
                pass

    def snapshot(self) -> dict:
        with self._lock:
            t, tid = self._track, self._id
        if t is None:
            return {"active": False, "id": ""}
        return {
            "active": True,
            "id": tid,
            "title": t.title,
            "artist": t.artist,
            "album": t.album,
            "source": t.source,
            "playing": t.playing,
            "position": t.position,
            "duration": t.duration,
            "has_cover": t.art is not None,
            "server_time": time.time(),
        }

    def cover(self) -> Optional[bytes]:
        with self._lock:
            return self._track.art if self._track else None


def _sniff(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:3] == b"GIF":
        return "image/gif"
    return "application/octet-stream"


def _handler(state: State):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *_):  # silencioso
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path in ("/", "/overlay"):
                html = (HERE / "overlay.html").read_bytes()
                self._send(200, html, "text/html; charset=utf-8")
            elif path == "/api/now":
                body = json.dumps(state.snapshot(), ensure_ascii=False).encode()
                self._send(200, body, "application/json; charset=utf-8")
            elif path == "/cover":
                art = state.cover()
                if art:
                    self._send(200, art, _sniff(art))
                else:
                    self._send(404, b"", "text/plain")
            else:
                self._send(404, b"not found", "text/plain")

    return H


def start_server(state: State, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer((host, port), _handler(state))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def run_headless(
    state: State,
    interval: float = 1.0,
    selected_player: Optional[str] = None,
) -> None:
    """Loop de leitura sem interface gráfica."""
    provider = make_provider()
    while True:
        try:
            if selected_player:
                state.update(provider.get(selected_player))
            else:
                state.update(provider.get())
        except Exception as e:  # noqa: BLE001
            print("erro:", e)
        time.sleep(interval)
