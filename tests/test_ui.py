import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication

import panels
import window
from providers import Track
from settings import Settings


class FakeProvider:
    def __init__(self, players: list[str], track: Track | None = None) -> None:
        self.players, self.track, self.asked = players, track, []

    def list_players(self) -> list[str]:
        return self.players

    def resolve_player(self, selected: str, players: list[str]):
        if selected in players:
            return selected
        base = selected.split(".")[0]
        matches = [p for p in players if p.split(".")[0] == base]
        return matches[0] if len(matches) == 1 else None

    def get(self, selected=None, players=None):
        self.asked.append(selected)
        if selected and self.resolve_player(selected, self.players) is None:
            return None
        return self.track


TRACK = Track(title="Heaven and Hell", artist="Black Sabbath", album="X", playing=True, duration=100)


class UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.settings = Settings(Path(self.tmp.name) / "settings.json")
        self.widgets = []

    def tearDown(self) -> None:
        for w in self.widgets:
            w.close()
        self.app.processEvents()

    def wait(self, predicate, timeout: float = 4.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        return False

    def make(self, cls, provider, *args, **kwargs):
        # a thread de leitura chama make_provider() depois do construtor: o patch dura o teste todo
        patcher = patch.object(window, "make_provider", return_value=provider)
        patcher.start()
        self.addCleanup(patcher.stop)
        w = cls(*args, **kwargs)
        self.widgets.append(w)
        return w

    # ---- diálogo de modo ----
    def test_mode_dialog_preselects_last_mode(self) -> None:
        self.assertEqual(panels.ModeDialog("obs").mode(), "obs")
        self.assertEqual(panels.ModeDialog("window").mode(), "window")
        self.assertEqual(panels.ModeDialog(None).mode(), "both")
        self.assertEqual(panels.ModeDialog("lixo").mode(), "both")

    def test_mode_dialog_user_choice(self) -> None:
        dialog = panels.ModeDialog("both")
        dialog._buttons["obs"].setChecked(True)
        self.assertEqual(dialog.mode(), "obs")

    # ---- janela principal ----
    def test_window_warns_when_saved_source_is_unavailable(self) -> None:
        provider = FakeProvider(["spotify"], TRACK)
        w = self.make(window.NowPlaying, provider, None, "deezer", False, self.settings)
        w.show()
        self.assertTrue(self.wait(lambda: w._missing == "deezer"))
        self.assertTrue(self.wait(lambda: w.title.text() == "Fonte indisponível"))
        self.assertIn("deezer", w.artist.text())
        self.assertIsNotNone(w._notice)  # aviso mostrado na abertura
        w._notice.close()
        self.assertEqual(self.settings.player, None)  # não sobrescreve a escolha salva sozinho

    def test_window_recovers_when_source_appears(self) -> None:
        provider = FakeProvider([], TRACK)
        w = self.make(window.NowPlaying, provider, None, "deezer", False, self.settings)
        w.show()
        self.assertTrue(self.wait(lambda: w._missing == "deezer"))
        w._notice.close()
        provider.players = ["deezer"]
        self.assertTrue(self.wait(lambda: w._missing is None and w.title.text() == "Heaven and Hell"))

    def test_window_follows_renamed_instance(self) -> None:
        provider = FakeProvider(["brave.instance9"], TRACK)
        w = self.make(window.NowPlaying, provider, None, "brave.instance1", False, self.settings)
        w.show()
        self.assertTrue(self.wait(lambda: w._selected_player == "brave.instance9"))
        self.assertIsNone(w._missing)
        self.assertIsNone(w._notice)
        self.assertTrue(self.wait(lambda: w.title.text() == "Heaven and Hell"))

    def test_window_saves_chosen_source(self) -> None:
        provider = FakeProvider(["spotify"], TRACK)
        w = self.make(window.NowPlaying, provider, None, None, False, self.settings)
        w._select_player("spotify")
        self.assertEqual(Settings(self.settings.path).player, "spotify")
        w._select_player(None)
        self.assertIsNone(Settings(self.settings.path).player)

    # ---- painel do modo OBS ----
    def test_control_window_lists_sources_and_saves_choice(self) -> None:
        provider = FakeProvider(["spotify", "brave.instance1"], TRACK)
        w = self.make(panels.ControlWindow, provider, None, "http://127.0.0.1:8765/overlay", None, False, self.settings)
        w.show()
        self.assertTrue(self.wait(lambda: w.combo.count() == 3))
        self.assertEqual([w.combo.itemText(i) for i in range(3)], ["Automático", "spotify", "brave"])
        w.combo.setCurrentIndex(1)
        w._on_activated(1)
        self.assertEqual(self.settings.player, "spotify")
        self.assertEqual(w.url.text(), "http://127.0.0.1:8765/overlay")

    def test_control_window_shows_unavailable_source(self) -> None:
        provider = FakeProvider(["spotify"], TRACK)
        w = self.make(panels.ControlWindow, provider, None, "http://x", "deezer", False, self.settings)
        w.show()
        self.assertTrue(self.wait(lambda: w._missing == "deezer"))
        w._notice.close()
        self.assertIn("deezer (indisponível)", [w.combo.itemText(i) for i in range(w.combo.count())])
        self.assertIn("Fonte indisponível", w.status.text())

    def test_control_window_updates_state_for_obs(self) -> None:
        class State:
            last = "unset"

            def update(self, t):
                State.last = t

        provider = FakeProvider(["spotify"], TRACK)
        w = self.make(panels.ControlWindow, provider, State(), "http://x", None, False, self.settings)
        w.show()
        self.assertTrue(self.wait(lambda: State.last is TRACK))
        self.assertIn("Black Sabbath – Heaven and Hell", w.status.text())


if __name__ == "__main__":
    unittest.main()
