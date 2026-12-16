"""Leitura da mídia que está tocando no sistema.

Windows -> SMTC (System Media Transport Controls) via `winsdk`
Linux   -> MPRIS via `playerctl` (apt install playerctl)
"""
from __future__ import annotations

import asyncio
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional


@dataclass
class Track:
    title: str = ""
    artist: str = ""
    album: str = ""
    art: Optional[bytes] = None  # bytes de imagem (png/jpg)
    position: float = 0.0  # segundos
    duration: float = 0.0  # segundos
    playing: bool = False
    source: str = ""  # app/player de origem


# --------------------------------------------------------------------------
# Windows
# --------------------------------------------------------------------------
class WindowsProvider:
    def __init__(self) -> None:
        from winsdk.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager,
        )

        self._Manager = Manager
        self._loop = asyncio.new_event_loop()
        self._art_key = None
        self._art: Optional[bytes] = None

    def get(self) -> Optional[Track]:
        return self._loop.run_until_complete(self._get())

    async def _read_thumbnail(self, ref) -> Optional[bytes]:
        from winsdk.windows.storage.streams import (
            Buffer,
            DataReader,
            InputStreamOptions,
        )

        stream = await ref.open_read_async()
        size = stream.size
        if not size:
            return None
        buf = Buffer(size)
        await stream.read_async(buf, size, InputStreamOptions.READ_AHEAD)
        reader = DataReader.from_buffer(buf)
        data = bytearray(buf.length)
        reader.read_bytes(data)
        return bytes(data)

    async def _get(self) -> Optional[Track]:
        mgr = await self._Manager.request_async()
        sess = mgr.get_current_session()
        if sess is None:
            return None

        props = await sess.try_get_media_properties_async()
        if props is None or not (props.title or props.artist):
            return None

        info = sess.get_playback_info()
        tl = sess.get_timeline_properties()
        playing = int(info.playback_status) == 4  # 4 = PLAYING

        # posição: o SMTC só atualiza em eventos, então extrapolamos
        position = tl.position.total_seconds()
        if playing:
            try:
                delta = datetime.now(timezone.utc) - tl.last_updated_time
                position += max(0.0, delta.total_seconds())
            except Exception:
                pass
        duration = (tl.end_time - tl.start_time).total_seconds()

        key = (props.title, props.artist, props.album_title)
        if key != self._art_key:
            self._art_key = key
            self._art = None
            if props.thumbnail:
                try:
                    self._art = await self._read_thumbnail(props.thumbnail)
                except Exception:
                    self._art = None

        return Track(
            title=props.title or "",
            artist=props.artist or "",
            album=props.album_title or "",
            art=self._art,
            position=position,
            duration=duration,
            playing=playing,
            source=(sess.source_app_user_model_id or "")
            .replace(".exe", "")
            .split("!")[0],
        )


# --------------------------------------------------------------------------
# Linux
# --------------------------------------------------------------------------
class LinuxProvider:
    SEP = "|||"
    FMT = SEP.join(
        [
            "{{status}}",
            "{{title}}",
            "{{artist}}",
            "{{album}}",
            "{{mpris:artUrl}}",
            "{{mpris:length}}",
            "{{position}}",
            "{{playerName}}",
        ]
    )

    def __init__(self) -> None:
        self._art_url = None
        self._art: Optional[bytes] = None

    def _fetch_art(self, url: str) -> Optional[bytes]:
        if not url:
            return None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "NowPlaying/1.0"})
            with urllib.request.urlopen(req, timeout=4) as r:
                return r.read()
        except Exception:
            return None

    def _run(self, *args: str) -> str:
        try:
            r = subprocess.run(["playerctl", *args], capture_output=True, text=True, timeout=3)
        except FileNotFoundError:
            raise RuntimeError("playerctl não encontrado. Instale: sudo apt install playerctl")
        except subprocess.TimeoutExpired:
            return ""
        return r.stdout

    def list_players(self) -> list[str]:
        return [p.strip() for p in self._run("-l").splitlines() if p.strip()]

    def get(
        self,
        selected_player: Optional[str] = None,
        players: Optional[list[str]] = None,
    ) -> Optional[Track]:
        def parse(line: str) -> Optional[list[str]]:
            parts = line.rstrip("\n").split(self.SEP)
            if len(parts) < 8 or not (parts[1] or parts[2]):
                return None
            return parts[:8]

        if players is None:
            players = self.list_players()

        if selected_player:
            if selected_player not in players:
                matches = [
                    player
                    for player in players
                    if player.split(".")[0].casefold() == selected_player.casefold()
                ]
                if len(matches) != 1:
                    return None
                selected_player = matches[0]
            row = parse(
                self._run("-p", selected_player, "metadata", "--format", self.FMT)
            )
            rows = [row] if row else []
        else:
            # A seleção padrão do playerctl respeita o player ativo, inclusive no navegador.
            default = parse(self._run("metadata", "--format", self.FMT))
            rows = [default] if default else []

            # Consulta cada player separadamente; o `-a` falha se algum não tem metadados.
            for name in players:
                parts = parse(self._run("-p", name, "metadata", "--format", self.FMT))
                if parts:
                    rows.append(parts)
        if not rows:
            return None
        # prefere quem está tocando
        rows.sort(key=lambda r: r[0] != "Playing")
        status, title, artist, album, art_url, length, pos, player = rows[0][:8]

        if art_url != self._art_url:
            self._art_url = art_url
            self._art = self._fetch_art(art_url)

        def us(v: str) -> float:
            try:
                return int(v) / 1_000_000
            except ValueError:
                return 0.0

        return Track(
            title=title,
            artist=artist,
            album=album,
            art=self._art,
            position=us(pos),
            duration=us(length),
            playing=status == "Playing",
            source=player.split(".")[0],
        )


def make_provider():
    if sys.platform.startswith("win"):
        return WindowsProvider()
    if sys.platform.startswith("linux"):
        return LinuxProvider()
    raise RuntimeError(f"Plataforma não suportada: {sys.platform}")