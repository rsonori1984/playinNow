import unittest
from unittest.mock import patch

from providers import LinuxProvider, player_labels


class LinuxProviderTests(unittest.TestCase):
    def test_reads_metadata_from_playerctl_default_player(self) -> None:
        provider = LinuxProvider()
        line = provider.SEP.join(
            [
                "Playing",
                "Iron Maiden - Fear Of The Dark (En Vivo!) 4K",
                "TVmainos",
                "",
                "",
                "455161000",
                "0",
                "brave",
            ]
        )

        def run(*args: str) -> str:
            if args == ("metadata", "--format", provider.FMT):
                return line + "\n"
            if args == ("-l",):
                return "brave.instance5849\n"
            return ""

        with (
            patch.object(provider, "_run", side_effect=run),
            patch.object(provider, "_fetch_art", return_value=None),
        ):
            track = provider.get()

        self.assertIsNotNone(track)
        assert track is not None
        self.assertEqual(track.title, "Iron Maiden - Fear Of The Dark (En Vivo!) 4K")
        self.assertEqual(track.artist, "TVmainos")
        self.assertTrue(track.playing)
        self.assertEqual(track.source, "brave")

    def test_selected_player_does_not_fall_back_to_other_sources(self) -> None:
        provider = LinuxProvider()
        selected = "rambox.instance123"
        players = [selected, "brave.instance456"]

        def run(*args: str) -> str:
            if args == ("-p", selected, "metadata", "--format", provider.FMT):
                return ""
            if args == ("metadata", "--format", provider.FMT):
                return provider.SEP.join(
                    ["Playing", "Live stream", "Channel", "", "", "1000000", "0", "brave"]
                )
            return ""

        with patch.object(provider, "_run", side_effect=run):
            track = provider.get(selected, players)

        self.assertIsNone(track)

    def test_resolve_player_follows_renamed_instance(self) -> None:
        provider = LinuxProvider()
        players = ["brave.instance9", "spotify"]
        self.assertEqual(provider.resolve_player("brave.instance1", players), "brave.instance9")
        self.assertEqual(provider.resolve_player("spotify", players), "spotify")
        self.assertEqual(provider.resolve_player("brave", players), "brave.instance9")
        self.assertIsNone(provider.resolve_player("vlc", players))

    def test_resolve_player_is_ambiguous_with_two_instances(self) -> None:
        provider = LinuxProvider()
        players = ["brave.instance8", "brave.instance9"]
        self.assertIsNone(provider.resolve_player("brave.instance1", players))
        self.assertEqual(provider.resolve_player("brave.instance8", players), "brave.instance8")

    def test_player_labels_use_full_id_only_for_duplicates(self) -> None:
        self.assertEqual(
            player_labels(["brave.instance8", "brave.instance9", "spotify"]),
            [("brave.instance8", "brave.instance8"), ("brave.instance9", "brave.instance9"), ("spotify", "spotify")],
        )
        self.assertEqual(player_labels(["brave.instance8"]), [("brave", "brave.instance8")])

    def _linux_with_art_url(self, provider: LinuxProvider, title: str, art_url: str):
        line = provider.SEP.join(["Playing", title, "Artist", "", art_url, "100000000", "0", "brave"])

        def run(*args: str) -> str:
            if args == ("metadata", "--format", provider.FMT):
                return line + "\n"
            return "brave.instance1\n" if args == ("-l",) else ""

        return run

    def test_art_is_retried_when_it_was_not_ready_yet(self) -> None:
        provider = LinuxProvider()
        run = self._linux_with_art_url(provider, "Song", "file:///tmp/cover")
        results = [None, b"IMG"]
        clock = [100.0]
        with (
            patch.object(provider, "_run", side_effect=run),
            patch.object(provider, "_fetch_art", side_effect=lambda url: results.pop(0)) as fetch,
            patch("providers.time.monotonic", side_effect=lambda: clock[0]),
        ):
            self.assertIsNone(provider.get().art)
            self.assertIsNone(provider.get().art)  # ainda dentro do intervalo: não busca de novo
            self.assertEqual(fetch.call_count, 1)
            clock[0] += 3
            self.assertEqual(provider.get().art, b"IMG")
            clock[0] += 3
            provider.get()
            self.assertEqual(fetch.call_count, 2)  # achou: não busca mais

    def test_art_is_refetched_when_track_changes_even_with_same_url(self) -> None:
        provider = LinuxProvider()
        current = {"title": "A"}
        data = {"A": b"cover-a", "B": b"cover-b"}

        def run(*args: str) -> str:
            if args == ("metadata", "--format", provider.FMT):
                return provider.SEP.join(
                    ["Playing", current["title"], "X", "", "file:///tmp/same", "1000000", "0", "brave"]
                ) + "\n"
            return "brave.instance1\n" if args == ("-l",) else ""

        with (
            patch.object(provider, "_run", side_effect=run),
            patch.object(provider, "_fetch_art", side_effect=lambda url: data[current["title"]]),
        ):
            self.assertEqual(provider.get().art, b"cover-a")
            current["title"] = "B"
            self.assertEqual(provider.get().art, b"cover-b")

    def test_refresh_discards_cached_art(self) -> None:
        provider = LinuxProvider()
        run = self._linux_with_art_url(provider, "Song", "file:///tmp/cover")
        arts = iter([b"one", b"two"])
        with (
            patch.object(provider, "_run", side_effect=run),
            patch.object(provider, "_fetch_art", side_effect=lambda url: next(arts)),
        ):
            first = provider.get().art
            self.assertEqual(provider.get().art, b"one")
            provider.refresh()
            self.assertEqual(provider.get().art, b"two")
        self.assertEqual(first, b"one")


if __name__ == "__main__":
    unittest.main()
