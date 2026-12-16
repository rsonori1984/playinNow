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


if __name__ == "__main__":
    unittest.main()
