"""Busca o nome do álbum quando o player não informa (ex.: Deezer no Windows).

Usa a API pública de busca do Deezer (sem chave). Só é consultada quando a faixa
chega sem álbum, uma vez por faixa, em segundo plano. Para evitar álbum errado,
o resultado só é aceito se artista e título baterem com o que está tocando.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import replace
from typing import Callable, Optional

from providers import Track

API = "https://api.deezer.com/search"
NOT_FOUND_TTL = 600.0  # sem resultado confiável: tenta de novo em 10 min
ERROR_TTL = 30.0  # falha de rede: tenta de novo em 30 s
MAX_CACHE = 256

_VERSION_SUFFIX = re.compile(
    r"\s+-\s+(?:\d{4}\s+)?(?:remaster|live|version|mono|stereo|remix|edit|deluxe|bonus)\b.*$",
    re.IGNORECASE,
)


def _norm_title(title: str) -> str:
    title = re.sub(r"[\(\[].*?[\)\]]", " ", title)  # "(Live)", "[Remastered 2009]"
    title = _VERSION_SUFFIX.sub("", title)  # " - 2009 Remaster"
    return re.sub(r"\W+", " ", title.casefold()).strip()


def _norm_artist(artist: str) -> str:
    return re.sub(r"\W+", " ", artist.casefold()).strip()


def _same_artist(wanted: str, found: str) -> bool:
    a, b = _norm_artist(wanted), _norm_artist(found)
    return bool(a and b) and (a == b or a in b or b in a)


def pick_album(results: list[dict], artist: str, title: str) -> str:
    """Primeiro resultado cujo artista e título batem; senão, string vazia."""
    wanted = _norm_title(title)
    for r in results:
        try:
            if _same_artist(artist, r["artist"]["name"]) and _norm_title(r["title"]) == wanted:
                return r["album"]["title"] or ""
        except (KeyError, TypeError):
            continue
    return ""


def _search(query: str) -> list[dict]:
    url = f"{API}?{urllib.parse.urlencode({'q': query, 'limit': 10})}"
    req = urllib.request.Request(url, headers={"User-Agent": "playinNow/1.0"})
    with urllib.request.urlopen(req, timeout=4) as r:
        return json.loads(r.read().decode("utf-8")).get("data", [])


def fetch_album(artist: str, title: str) -> str:
    artist, title = artist.replace('"', " "), title.replace('"', " ")
    for query in (f'artist:"{artist}" track:"{title}"', f"{artist} {title}"):
        album = pick_album(_search(query), artist, title)
        if album:
            return album
    return ""


class AlbumLookup:
    """Completa `track.album` sem bloquear o loop de leitura."""

    def __init__(self, fetch: Callable[[str, str], str] = fetch_album) -> None:
        self._fetch = fetch
        self._lock = threading.Lock()
        self._cache: dict[tuple[str, str], tuple[str, float]] = {}  # chave -> (álbum, expira)
        self._pending: set[tuple[str, str]] = set()

    def enrich(self, track: Optional[Track]) -> Optional[Track]:
        if track is None or track.album or not (track.title and track.artist):
            return track
        key = (track.artist.casefold(), track.title.casefold())
        start = False
        with self._lock:
            hit = self._cache.get(key)
            if hit and (hit[0] or time.monotonic() < hit[1]):
                album = hit[0]
            else:
                album = ""
                if key not in self._pending:
                    self._pending.add(key)
                    start = True
        if start:
            threading.Thread(
                target=self._work, args=(key, track.artist, track.title), daemon=True
            ).start()
        return replace(track, album=album) if album else track

    def clear(self) -> None:
        """Esquece os álbuns já buscados (troca de faixa e botão de atualizar)."""
        with self._lock:
            self._cache.clear()

    def _work(self, key: tuple[str, str], artist: str, title: str) -> None:
        try:
            album = self._fetch(artist, title)
            expires = time.monotonic() + (0 if album else NOT_FOUND_TTL)
        except Exception:  # noqa: BLE001 - rede fora do ar, JSON inválido etc.
            album, expires = "", time.monotonic() + ERROR_TTL
        with self._lock:
            self._pending.discard(key)
            self._cache[key] = (album, expires)
            while len(self._cache) > MAX_CACHE:
                self._cache.pop(next(iter(self._cache)))
