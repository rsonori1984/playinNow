import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton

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

    refreshed = 0

    def refresh(self) -> None:
        self.refreshed += 1

    def get(self, selected=None, players=None):
        self.asked.append(selected)
        if selected and self.resolve_player(selected, self.players) is None:
            return None
        return self.track


TRACK = Track(title="Heaven and Hell", artist="Black Sabbath", album="X", playing=True, duration=100)


def png_bytes(gray: int = 128) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QColor, QImage

    image = QImage(8, 8, QImage.Format_RGB32)
    image.fill(QColor(gray, 255 - gray, gray))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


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

    def test_tray_close_hides_window_without_quitting(self) -> None:
        w = self.make(window.NowPlaying, FakeProvider([], None), None, None, False, self.settings)
        self.settings.minimize_to_tray = True
        w.show()
        with patch.object(window, "ensure_system_tray"):
            self.assertFalse(w.close())
        self.assertFalse(w.isVisible())
        self.settings.minimize_to_tray = False

    def test_app_keeps_running_when_last_window_is_hidden(self) -> None:
        self.app.setQuitOnLastWindowClosed(False)
        self.assertFalse(self.app.quitOnLastWindowClosed())

    def test_real_quit_bypasses_remembered_tray_action(self) -> None:
        w = self.make(window.NowPlaying, FakeProvider([], None), None, None, False, self.settings)
        w.show()
        self.app._playinnow_quitting = True
        event = QCloseEvent()
        with patch.object(window, "ensure_system_tray") as tray:
            w.closeEvent(event)
        tray.assert_not_called()
        self.app._playinnow_quitting = False

    def test_quit_stops_registered_pollers(self) -> None:
        class FakePoller:
            def __init__(self) -> None:
                self.interrupted = False
                self.waited = False

            def isRunning(self) -> bool:
                return True

            def requestInterruption(self) -> None:
                self.interrupted = True

            def wait(self, timeout: int) -> None:
                self.waited = timeout

        class FakeWindow:
            pass

        poller = FakePoller()
        fake_window = FakeWindow()
        fake_window.poller = poller
        self.app._playinnow_windows = [fake_window]

        window.stop_playinnow_workers()

        self.assertTrue(poller.interrupted)
        self.assertEqual(poller.waited, 3000)

    def test_poller_suppresses_message_filter_cancellation_only(self) -> None:
        cancelled = OSError("Call was canceled by the message filter")
        cancelled.winerror = window.WINDOWS_MESSAGE_FILTER_CANCELLED

        class ErrorProvider:
            errors = iter((cancelled, RuntimeError("other failure")))

            def list_players(self):
                error = next(self.errors)
                raise error

        class TestPoller(window.Poller):
            def __init__(self):
                super().__init__(album_lookup=False)
                self._checks = iter((False, False, True))

            def isInterruptionRequested(self):
                return next(self._checks)

            def msleep(self, _):
                pass

        poller = TestPoller()
        errors = []
        poller.error.connect(errors.append)
        with patch.object(window, "make_provider", return_value=ErrorProvider()):
            poller.run()

        self.assertEqual(errors, ["other failure"])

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

    def test_window_is_not_always_on_top_by_default(self) -> None:
        w = self.make(window.NowPlaying, FakeProvider([], None), None, None, False, self.settings)
        self.assertFalse(bool(w.windowFlags() & window.Qt.WindowStaysOnTopHint))

    def test_always_on_top_is_remembered(self) -> None:
        w = self.make(window.NowPlaying, FakeProvider([], None), None, None, False, self.settings)
        w._set_top(True)
        self.assertTrue(Settings(self.settings.path).always_on_top)
        self.assertTrue(bool(w.windowFlags() & window.Qt.WindowStaysOnTopHint))
        w._set_top(False)
        self.assertFalse(Settings(self.settings.path).always_on_top)

        self.settings.always_on_top = True
        again = self.make(window.NowPlaying, FakeProvider([], None), None, None, False, self.settings)
        self.assertTrue(bool(again.windowFlags() & window.Qt.WindowStaysOnTopHint))

    def test_window_saves_chosen_source(self) -> None:
        provider = FakeProvider(["spotify"], TRACK)
        w = self.make(window.NowPlaying, provider, None, None, False, self.settings)
        w._select_player("spotify")
        self.assertEqual(Settings(self.settings.path).player, "spotify")
        w._select_player(None)
        self.assertIsNone(Settings(self.settings.path).player)

    def test_window_applies_cover_that_arrives_after_the_title(self) -> None:
        provider = FakeProvider(["spotify"], Track(title="Song", artist="A", playing=True, duration=10))
        w = self.make(window.NowPlaying, provider, None, None, False, self.settings)
        w.show()
        self.assertTrue(self.wait(lambda: w.title.text() == "Song"))
        self.assertTrue(w.cover.pixmap() is None or w.cover.pixmap().isNull())
        provider.track = Track(title="Song", artist="A", playing=True, duration=10, art=png_bytes())
        self.assertTrue(self.wait(lambda: w.cover.pixmap() is not None and not w.cover.pixmap().isNull()))

    def test_window_replaces_cover_when_art_changes_for_same_track(self) -> None:
        first, second = png_bytes(255), png_bytes(0)
        provider = FakeProvider(["spotify"], Track(title="Song", artist="A", art=first, duration=10))
        w = self.make(window.NowPlaying, provider, None, None, False, self.settings)
        w.show()
        self.assertTrue(self.wait(lambda: w._bg is not None))
        before = w._accent.name()
        provider.track = Track(title="Song", artist="A", art=second, duration=10)
        self.assertTrue(self.wait(lambda: w._accent.name() != before))

    def test_track_change_clears_provider_cache(self) -> None:
        provider = FakeProvider(["spotify"], Track(title="One", artist="A", duration=10))
        w = self.make(window.NowPlaying, provider, None, None, False, self.settings)
        w.show()
        self.assertTrue(self.wait(lambda: provider.refreshed >= 1))
        count = provider.refreshed
        time.sleep(1.3)
        self.app.processEvents()
        self.assertEqual(provider.refreshed, count)  # mesma faixa: não limpa de novo
        provider.track = Track(title="Two", artist="A", duration=10)
        self.assertTrue(self.wait(lambda: provider.refreshed > count))

    def test_refresh_action_clears_provider_and_bumps_overlay_state(self) -> None:
        from server import State

        provider = FakeProvider(["spotify"], TRACK)
        state = State()
        w = self.make(window.NowPlaying, provider, state, None, False, self.settings)
        w.show()
        self.assertTrue(self.wait(lambda: state.snapshot().get("active")))
        count, old_id = provider.refreshed, state.snapshot()["id"]
        w.refresh()
        self.assertTrue(self.wait(lambda: provider.refreshed > count))
        self.assertNotEqual(state.snapshot()["id"], old_id)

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

    def test_control_window_exit_button_honors_minimize_to_tray(self) -> None:
        w = self.make(
            panels.ControlWindow,
            FakeProvider([], None),
            None,
            "http://127.0.0.1:8765/overlay",
            None,
            False,
            self.settings,
        )
        self.settings.minimize_to_tray = True
        w.show()
        quit_button = next(
            button for button in w.findChildren(QPushButton) if button.text() == "Sair"
        )
        with patch.object(panels, "ensure_system_tray") as tray:
            quit_button.click()
        tray.assert_called_once_with(w)
        self.assertFalse(w.isVisible())
        self.settings.minimize_to_tray = False

    def test_control_window_minimize_option_persists(self) -> None:
        w = self.make(
            panels.ControlWindow,
            FakeProvider([], None),
            None,
            "http://127.0.0.1:8765/overlay",
            None,
            False,
            self.settings,
        )
        checkbox = w.findChild(QCheckBox)
        self.assertIsNotNone(checkbox)
        self.assertFalse(checkbox.isChecked())
        checkbox.setChecked(True)
        self.assertTrue(Settings(self.settings.path).minimize_to_tray)
        checkbox.setChecked(False)
        self.assertFalse(Settings(self.settings.path).minimize_to_tray)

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
