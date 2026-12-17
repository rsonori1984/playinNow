import asyncio
import sys
import types
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from providers import WindowsProvider, display_name


class FakeProps:
    def __init__(self, title: str, artist: str) -> None:
        self.title, self.artist, self.album_title, self.thumbnail = title, artist, "", None


class FakeSession:
    def __init__(self, app_id: str, title: str = "", artist: str = "", status: int = 4) -> None:
        self.source_app_user_model_id = app_id
        self._props = FakeProps(title, artist)
        self._status = status

    async def try_get_media_properties_async(self):
        return self._props

    def get_playback_info(self):
        return types.SimpleNamespace(playback_status=self._status)

    def get_timeline_properties(self):
        return types.SimpleNamespace(
            position=timedelta(seconds=10),
            start_time=timedelta(0),
            end_time=timedelta(seconds=200),
            last_updated_time=datetime.now(timezone.utc),
        )


class FakeManager:
    def __init__(self, sessions, current=None) -> None:
        self._sessions, self._current = sessions, current

    def get_sessions(self):
        return list(self._sessions)

    def get_current_session(self):
        return self._current


def make_provider(manager: FakeManager) -> WindowsProvider:
    async def request_async():
        return manager

    module = types.ModuleType("winsdk.windows.media.control")
    module.GlobalSystemMediaTransportControlsSessionManager = types.SimpleNamespace(
        request_async=request_async
    )
    for name in ("winsdk", "winsdk.windows", "winsdk.windows.media"):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules["winsdk.windows.media.control"] = module
    return WindowsProvider()


DEEZER = "Deezer.6202176ABCDEF_abcdefghijk12"
SPOTIFY = "Spotify"
CHROME = "chrome"


class WindowsProviderTests(unittest.TestCase):
    def test_lists_unique_players(self) -> None:
        mgr = FakeManager([FakeSession(DEEZER), FakeSession(SPOTIFY), FakeSession(SPOTIFY + ".exe")])
        provider = make_provider(mgr)
        self.assertEqual(provider.list_players(), [DEEZER, SPOTIFY])

    def test_automatic_prefers_playing_session(self) -> None:
        paused = FakeSession(SPOTIFY, "Paused song", "A", status=5)
        playing = FakeSession(DEEZER, "Playing song", "B", status=4)
        provider = make_provider(FakeManager([paused, playing], current=paused))
        track = provider.get()
        self.assertEqual(track.title, "Playing song")
        self.assertTrue(track.playing)

    def test_selected_player_by_full_id_and_by_short_name(self) -> None:
        a = FakeSession(SPOTIFY, "Spotify song", "A")
        b = FakeSession(DEEZER, "Deezer song", "B")
        provider = make_provider(FakeManager([a, b], current=a))
        self.assertEqual(provider.get(DEEZER).title, "Deezer song")
        self.assertEqual(provider.get("deezer").title, "Deezer song")
        self.assertEqual(provider.get("SPOTIFY").title, "Spotify song")

    def test_selected_player_does_not_fall_back_to_other_sources(self) -> None:
        a = FakeSession(SPOTIFY, "Spotify song", "A")
        provider = make_provider(FakeManager([a], current=a))
        self.assertIsNone(provider.get(DEEZER))
        self.assertIsNone(provider.get("unknown"))

    def test_selected_player_without_media_returns_none(self) -> None:
        empty = FakeSession(DEEZER)
        other = FakeSession(SPOTIFY, "Spotify song", "A")
        provider = make_provider(FakeManager([empty, other], current=other))
        self.assertIsNone(provider.get(DEEZER))

    def test_no_sessions(self) -> None:
        provider = make_provider(FakeManager([]))
        self.assertIsNone(provider.get())
        self.assertEqual(provider.list_players(), [])


class WindowsArtTests(unittest.TestCase):
    def make(self, thumbnail):
        sess = FakeSession(SPOTIFY, "Song", "Artist")
        sess._props.thumbnail = thumbnail
        provider = make_provider(FakeManager([sess], current=sess))
        return provider, sess

    def test_stale_thumbnail_is_replaced_shortly_after_track_change(self) -> None:
        provider, _ = self.make(object())
        reads = iter([b"previous-track-cover", b"new-cover"])

        async def read(ref):
            return next(reads)

        clock = [1000.0]
        with patch.object(provider, "_read_thumbnail", side_effect=read), patch(
            "providers.time.monotonic", side_effect=lambda: clock[0]
        ):
            self.assertEqual(provider.get().art, b"previous-track-cover")
            clock[0] += 2.5
            self.assertEqual(provider.get().art, b"new-cover")

    def test_thumbnail_is_not_reread_every_second(self) -> None:
        provider, _ = self.make(object())
        calls = []

        async def read(ref):
            calls.append(1)
            return b"cover"

        clock = [1000.0]
        with patch.object(provider, "_read_thumbnail", side_effect=read), patch(
            "providers.time.monotonic", side_effect=lambda: clock[0]
        ):
            provider.get()
            clock[0] += 1
            provider.get()
            self.assertEqual(len(calls), 1)
            clock[0] += 20  # janela de 10 s acabou e já há capa: para de reler
            provider.get()
            provider.get()
            self.assertEqual(len(calls), 1)

    def test_missing_thumbnail_is_picked_up_when_it_appears(self) -> None:
        provider, sess = self.make(None)

        async def read(ref):
            return b"late-cover"

        clock = [1000.0]
        with patch.object(provider, "_read_thumbnail", side_effect=read), patch(
            "providers.time.monotonic", side_effect=lambda: clock[0]
        ):
            self.assertIsNone(provider.get().art)
            clock[0] += 30
            sess._props.thumbnail = object()
            self.assertEqual(provider.get().art, b"late-cover")

    def test_refresh_rereads_thumbnail(self) -> None:
        provider, _ = self.make(object())
        reads = iter([b"one", b"two"])

        async def read(ref):
            return next(reads)

        clock = [1000.0]
        with patch.object(provider, "_read_thumbnail", side_effect=read), patch(
            "providers.time.monotonic", side_effect=lambda: clock[0]
        ):
            self.assertEqual(provider.get().art, b"one")
            provider.refresh()
            self.assertEqual(provider.get().art, b"two")


class DisplayNameTests(unittest.TestCase):
    def test_names(self) -> None:
        self.assertEqual(display_name(DEEZER), "Deezer")
        self.assertEqual(display_name("brave.instance5849"), "brave")
        self.assertEqual(display_name("Spotify.exe"), "Spotify")
        self.assertEqual(display_name("Microsoft.ZuneMusic_8wekyb3d8bbwe!App"), "ZuneMusic")
        self.assertEqual(display_name("chrome"), "chrome")


if __name__ == "__main__":
    unittest.main()
