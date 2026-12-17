import json
import tempfile
import unittest
from pathlib import Path

from settings import Settings


class SettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name) / "sub" / "settings.json"

    def test_defaults_when_file_missing(self) -> None:
        s = Settings(self.path)
        self.assertIsNone(s.mode)
        self.assertIsNone(s.player)

    def test_persists_between_instances(self) -> None:
        s = Settings(self.path)
        s.mode = "obs"
        s.player = "Deezer.62021768415AF_q7m17pa7q8kj0"
        again = Settings(self.path)
        self.assertEqual(again.mode, "obs")
        self.assertEqual(again.player, "Deezer.62021768415AF_q7m17pa7q8kj0")

    def test_automatic_is_remembered_as_none(self) -> None:
        s = Settings(self.path)
        s.player = "brave"
        s.player = None
        self.assertIsNone(Settings(self.path).player)

    def test_invalid_values_are_ignored(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"mode": "nope", "player": 5}), encoding="utf-8")
        s = Settings(self.path)
        self.assertIsNone(s.mode)
        self.assertIsNone(s.player)
        s.mode = "invalid"
        self.assertIsNone(s.mode)

    def test_always_on_top_defaults_to_off_and_persists(self) -> None:
        s = Settings(self.path)
        self.assertFalse(s.always_on_top)
        s.always_on_top = True
        self.assertTrue(Settings(self.path).always_on_top)
        s.always_on_top = False
        self.assertFalse(Settings(self.path).always_on_top)

    def test_always_on_top_ignores_invalid_values(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"always_on_top": "yes"}), encoding="utf-8")
        self.assertFalse(Settings(self.path).always_on_top)

    def test_minimize_to_tray_defaults_and_persists(self) -> None:
        s = Settings(self.path)
        self.assertFalse(s.minimize_to_tray)
        s.minimize_to_tray = True
        self.assertTrue(Settings(self.path).minimize_to_tray)
        s.minimize_to_tray = False
        self.assertFalse(Settings(self.path).minimize_to_tray)

    def test_minimize_to_tray_ignores_invalid_values(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"minimize_to_tray": "yes"}), encoding="utf-8")
        s = Settings(self.path)
        self.assertFalse(s.minimize_to_tray)

    def test_corrupted_file_does_not_crash(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{ not json", encoding="utf-8")
        self.assertIsNone(Settings(self.path).player)
        self.path.write_text("[1, 2]", encoding="utf-8")
        self.assertIsNone(Settings(self.path).mode)

    def test_unwritable_location_is_ignored(self) -> None:
        blocker = Path(self.dir.name) / "file"
        blocker.write_text("x")
        s = Settings(blocker / "settings.json")  # pai é um arquivo: não dá para gravar
        s.player = "brave"  # não deve lançar exceção
        self.assertEqual(s.player, "brave")


if __name__ == "__main__":
    unittest.main()
