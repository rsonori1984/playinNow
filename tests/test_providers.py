import unittest
from unittest.mock import patch

from providers import LinuxProvider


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


if __name__ == "__main__":
    unittest.main()
