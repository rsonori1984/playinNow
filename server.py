"""Servidor local para integração com o OBS.

Endpoints (padrão http://127.0.0.1:8765):
  /          ou /overlay  -> página para usar como Browser Source
  /api/now                -> JSON com a faixa atual
  /cover                  -> imagem da capa
"""
from __future__ import annotations

import hashlib
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

from album_lookup import AlbumLookup
from providers import Track, display_name, make_provider

HERE = Path(__file__).parent


class State:
    """Última faixa lida, compartilhada entre o poller e o servidor HTTP."""

    def __init__(self, text_file: Optional[str] = None) -> None:
        self._lock = threading.Lock()
        self._track: Optional[Track] = None
        self._id = ""
        self._epoch = 0  # sobe quando o usuário pede "atualizar": força o overlay a recarregar
        self._text_file = Path(text_file) if text_file else None
        self._last_text = None

    def refresh(self) -> None:
        """Muda o id da faixa atual: o overlay recarrega capa e cores."""
        with self._lock:
            self._epoch += 1
            if self._track is not None:
                self._id = self._make_id(self._track)

    def _make_id(self, t: Track) -> str:
        h = hashlib.md5(
            f"{t.title}|{t.artist}|{self._epoch}".encode()
            + (hashlib.md5(t.art).digest() if t.art else b"")
        )
        return h.hexdigest()[:12]

    def update(self, t: Optional[Track]) -> None:
        with self._lock:
            self._track = t
            if t is None:
                self._id = ""
            else:
                self._id = self._make_id(t)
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


def log(message: str) -> None:
    """print seguro: em executável sem console (Windows) o stdout não existe."""
    if sys.stdout is not None:
        print(message, flush=True)


def run_headless(
    state: State,
    interval: float = 1.0,
    selected_player: Optional[str] = None,
    album_lookup: bool = True,
) -> None:
    """Loop de leitura sem interface gráfica."""
    try:
        provider = make_provider()
    except Exception as e:  # noqa: BLE001
        log(f"erro: {e}")
        raise SystemExit(1)
    lookup = AlbumLookup() if album_lookup else None
    last_available = None
    last_error = None
    last_identity = None
    while True:
        try:
            players = provider.list_players()
            available = True
            if selected_player:
                resolved = provider.resolve_player(selected_player, players)
                available = resolved is not None
                selected_player = resolved or selected_player
            if available != last_available:
                if not available:
                    log(
                        f"AVISO: a fonte '{display_name(selected_player)}' não está disponível. "
                        "A leitura volta sozinha quando o app abrir; ou use --player para trocar."
                    )
                elif last_available is False:
                    log(f"Fonte '{display_name(selected_player)}' disponível.")
                last_available = available
            track = provider.get(selected_player, players)
            identity = (track.title, track.artist) if track else None
            if identity != last_identity:  # faixa trocou/terminou: não carrega capa nem álbum velhos
                last_identity = identity
                provider.refresh()
                if lookup:
                    lookup.clear()
            state.update(lookup.enrich(track) if lookup else track)
            last_error = None
        except Exception as e:  # noqa: BLE001
            if str(e) != last_error:  # não repete a mesma mensagem a cada segundo
                last_error = str(e)
                log(f"erro: {e}")
        time.sleep(interval)
