"""Leitura da mídia que está tocando no sistema.

Windows -> SMTC (System Media Transport Controls) via `winsdk`
Linux   -> MPRIS via `playerctl` (apt install playerctl)
"""
from __future__ import annotations

import asyncio
import re
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional


ART_SETTLE_SECONDS = 10.0  # janela em que a capa é relida após trocar de faixa
ART_RETRY_SECONDS = 2.0
ART_MAX_TRIES = 10


def display_name(player: str) -> str:
    """Nome curto para o menu: 'brave.instance5849' -> 'brave', 'Deezer.6202176..._hash' -> 'Deezer'."""
    name = player.split("!")[0]
    if name.lower().endswith(".exe"):
        name = name[:-4]
    name = re.sub(r"_[a-z0-9]{13}$", "", name)  # sufixo de hash de apps da Microsoft Store
    parts = [p for p in name.split(".") if p]
    if len(parts) > 1 and parts[0].casefold() == "microsoft":
        return parts[1]
    return parts[0] if parts else player


def player_labels(players: list[str]) -> list[tuple[str, str]]:
    """[(rótulo, id)] para menus: nome curto, ou o id completo se dois players tiverem o mesmo nome."""
    counts: dict[str, int] = {}
    for p in players:
        counts[display_name(p)] = counts.get(display_name(p), 0) + 1
    return [(display_name(p) if counts[display_name(p)] == 1 else p, p) for p in players]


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
        self._art_until = 0.0  # até quando reler a capa após uma troca de faixa
        self._art_next = 0.0

    def refresh(self) -> None:
        """Descarta a capa guardada; a próxima leitura busca de novo."""
        self._art_key = None

    @staticmethod
    def _key(sess) -> str:
        """Identificador estável do app (não muda quando o app reinicia)."""
        return (sess.source_app_user_model_id or "").replace(".exe", "").split("!")[0]

    @staticmethod
    def _resolve(selected: str, keys: list[str]) -> Optional[str]:
        """Aceita o identificador completo ou o nome curto (ex.: 'deezer'), se for único."""
        keys = list(dict.fromkeys(keys))
        wanted = selected.casefold()
        for key in keys:
            if key.casefold() == wanted:
                return key
        matches = [k for k in keys if display_name(k).casefold() == wanted]
        return matches[0] if len(matches) == 1 else None

    def list_players(self) -> list[str]:
        return self._loop.run_until_complete(self._list_players())

    def resolve_player(self, selected: str, players: list[str]) -> Optional[str]:
        """Id atual do player escolhido, ou None se ele não está disponível."""
        return self._resolve(selected, players)

    async def _list_players(self) -> list[str]:
        mgr = await self._Manager.request_async()
        keys = [self._key(s) for s in mgr.get_sessions()]
        return [k for k in dict.fromkeys(keys) if k]

    def get(
        self,
        selected_player: Optional[str] = None,
        players: Optional[list[str]] = None,  # ignorado: mantido por compatibilidade com o Linux
    ) -> Optional[Track]:
        return self._loop.run_until_complete(self._get(selected_player))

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

    async def _get(self, selected_player: Optional[str] = None) -> Optional[Track]:
        mgr = await self._Manager.request_async()
        sessions = list(mgr.get_sessions())

        if selected_player:
            # fonte escolhida: nunca cai para outro app
            key = self._resolve(selected_player, [self._key(s) for s in sessions])
            candidates = [s for s in sessions if key and self._key(s) == key]
        else:
            # automático: a sessão "atual" do Windows primeiro
            current = mgr.get_current_session()
            current_key = self._key(current) if current is not None else None
            candidates = sorted(sessions, key=lambda s: self._key(s) != current_key)

        found = []  # (sessão, propriedades, tocando?)
        for sess in candidates:
            props = await sess.try_get_media_properties_async()
            if props is None or not (props.title or props.artist):
                continue
            playing = int(sess.get_playback_info().playback_status) == 4  # 4 = PLAYING
            found.append((sess, props, playing))
        if not found:
            return None
        # prefere quem está tocando
        sess, props, playing = next((f for f in found if f[2]), found[0])

        tl = sess.get_timeline_properties()
        # posição: o SMTC só atualiza em eventos, então extrapolamos
        position = tl.position.total_seconds()
        if playing:
            try:
                delta = datetime.now(timezone.utc) - tl.last_updated_time
                position += max(0.0, delta.total_seconds())
            except Exception:
                pass
        duration = (tl.end_time - tl.start_time).total_seconds()

        # O SMTC costuma publicar o título antes da capa nova (por instantes a miniatura ainda é a
        # da faixa anterior). Por isso a capa é relida a cada 2 s nos primeiros 10 s da faixa e,
        # se continuar ausente, até aparecer.
        now = time.monotonic()
        key = (self._key(sess), props.title, props.artist, props.album_title)
        if key != self._art_key:
            self._art_key = key
            self._art = None
            self._art_until = now + ART_SETTLE_SECONDS
            self._art_next = 0.0
        if props.thumbnail and now >= self._art_next and (self._art is None or now < self._art_until):
            self._art_next = now + ART_RETRY_SECONDS
            try:
                data = await self._read_thumbnail(props.thumbnail)
                if data:
                    self._art = data
            except Exception:
                pass

        return Track(
            title=props.title or "",
            artist=props.artist or "",
            album=props.album_title or "",
            art=self._art,
            position=position,
            duration=duration,
            playing=playing,
            source=self._key(sess),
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
        self._art_track: Optional[tuple[str, str]] = None
        self._art: Optional[bytes] = None
        self._art_tries = 0
        self._art_next = 0.0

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

    def refresh(self) -> None:
        """Descarta a capa guardada; a próxima leitura busca de novo."""
        self._art_url = None

    def list_players(self) -> list[str]:
        return [p.strip() for p in self._run("-l").splitlines() if p.strip()]

    def resolve_player(self, selected: str, players: list[str]) -> Optional[str]:
        """Id atual do player escolhido, ou None se ele não está disponível.

        O número da instância (brave.instance123) muda quando o app reinicia, então, se o id
        exato sumiu, aceita o único player com o mesmo nome base.
        """
        if selected in players:
            return selected
        base = selected.split(".")[0].casefold()
        matches = [p for p in players if p.split(".")[0].casefold() == base]
        return matches[0] if len(matches) == 1 else None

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
            resolved = self.resolve_player(selected_player, players)
            if resolved is None:
                return None
            selected_player = resolved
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

        # Rebusca quando a URL ou a faixa mudam (o Chromium pode reaproveitar o mesmo arquivo
        # temporário) e tenta de novo, com intervalo, se a capa ainda não estava pronta.
        now = time.monotonic()
        track_key = (title, artist)
        if art_url != self._art_url or track_key != self._art_track:
            self._art_url, self._art_track = art_url, track_key
            self._art, self._art_tries, self._art_next = None, 0, 0.0
        if art_url and self._art is None and self._art_tries < ART_MAX_TRIES and now >= self._art_next:
            self._art_tries += 1
            self._art_next = now + ART_RETRY_SECONDS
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