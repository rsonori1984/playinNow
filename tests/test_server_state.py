import unittest

from providers import Track
from server import State


class StateTests(unittest.TestCase):
    def test_id_changes_when_art_arrives_or_refresh_is_requested(self) -> None:
        state = State()
        state.update(Track(title="Song", artist="A"))
        without_art = state.snapshot()["id"]
        state.update(Track(title="Song", artist="A", art=b"cover"))
        with_art = state.snapshot()["id"]
        self.assertNotEqual(without_art, with_art)

        state.refresh()
        self.assertNotEqual(state.snapshot()["id"], with_art)

    def test_album_arriving_later_keeps_the_same_id(self) -> None:
        state = State()
        state.update(Track(title="Song", artist="A", art=b"cover"))
        before = state.snapshot()["id"]
        state.update(Track(title="Song", artist="A", art=b"cover", album="Found later"))
        self.assertEqual(state.snapshot()["id"], before)
        self.assertEqual(state.snapshot()["album"], "Found later")

    def test_refresh_without_track_is_harmless(self) -> None:
        state = State()
        state.refresh()
        self.assertFalse(state.snapshot()["active"])


if __name__ == "__main__":
    unittest.main()
