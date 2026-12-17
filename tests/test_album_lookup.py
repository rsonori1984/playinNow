import time
import unittest
from unittest.mock import patch

import album_lookup
from album_lookup import AlbumLookup, fetch_album, pick_album
from providers import Track

RESULTS = [
    {"title": "Heaven and Hell - 2009 Remaster", "artist": {"name": "Black Sabbath"},
     "album": {"title": "Heaven and Hell (Deluxe Edition)"}},
    {"title": "Other song", "artist": {"name": "Someone Else"}, "album": {"title": "Nope"}},
]


def wait_for(predicate, timeout: float = 2.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


class PickAlbumTests(unittest.TestCase):
    def test_matches_artist_and_title_ignoring_version_suffix(self) -> None:
        self.assertEqual(pick_album(RESULTS, "Black Sabbath", "Heaven and Hell"), "Heaven and Hell (Deluxe Edition)")

    def test_rejects_wrong_artist_or_title(self) -> None:
        self.assertEqual(pick_album(RESULTS, "TVmainos", "Heaven and Hell"), "")
        self.assertEqual(pick_album(RESULTS, "Black Sabbath", "Paranoid"), "")

    def test_does_not_strip_dash_in_regular_titles(self) -> None:
        results = [{"title": "Iron Maiden - Wasted Years", "artist": {"name": "X"}, "album": {"title": "A"}}]
        self.assertEqual(pick_album(results, "X", "Iron Maiden - Wasted Years"), "A")

    def test_malformed_results_are_ignored(self) -> None:
        self.assertEqual(pick_album([{}, {"title": "x"}, None], "a", "x"), "")


class FetchAlbumTests(unittest.TestCase):
    def test_falls_back_to_plain_query(self) -> None:
        queries = []

        def search(q: str):
            queries.append(q)
            return [] if len(queries) == 1 else RESULTS

        with patch.object(album_lookup, "_search", side_effect=search):
            album = fetch_album("Black Sabbath", 'Heaven "and" Hell')
        self.assertEqual(len(queries), 2)
        self.assertNotIn('"and"', queries[0])  # aspas do título não quebram a consulta
        self.assertEqual(album, "Heaven and Hell (Deluxe Edition)")

    def test_found_on_first_query(self) -> None:
        with patch.object(album_lookup, "_search", return_value=RESULTS) as s:
            self.assertEqual(fetch_album("Black Sabbath", "Heaven and Hell"), "Heaven and Hell (Deluxe Edition)")
        self.assertEqual(s.call_count, 1)


class AlbumLookupTests(unittest.TestCase):
    def track(self, **kw) -> Track:
        data = dict(title="Heaven and Hell", artist="Black Sabbath", album="")
        data.update(kw)
        return Track(**data)

    def test_fills_album_in_background_then_uses_cache(self) -> None:
        calls = []

        def fetch(artist: str, title: str) -> str:
            calls.append((artist, title))
            return "Heaven and Hell"

        lookup = AlbumLookup(fetch)
        first = lookup.enrich(self.track())
        self.assertEqual(first.album, "")  # não bloqueia: o álbum chega na próxima leitura
        self.assertTrue(wait_for(lambda: lookup.enrich(self.track()).album == "Heaven and Hell"))
        lookup.enrich(self.track())
        self.assertEqual(len(calls), 1)

    def test_keeps_album_from_player_and_skips_incomplete_tracks(self) -> None:
        lookup = AlbumLookup(lambda a, t: self.fail("não deveria buscar"))
        self.assertEqual(lookup.enrich(self.track(album="Real")).album, "Real")
        self.assertEqual(lookup.enrich(self.track(artist="")).album, "")
        self.assertIsNone(lookup.enrich(None))

    def test_network_error_does_not_crash_and_is_not_retried_immediately(self) -> None:
        calls = []

        def fetch(artist: str, title: str) -> str:
            calls.append(1)
            raise OSError("sem rede")

        lookup = AlbumLookup(fetch)
        lookup.enrich(self.track())
        self.assertTrue(wait_for(lambda: len(calls) == 1 and not lookup._pending))
        self.assertEqual(lookup.enrich(self.track()).album, "")
        time.sleep(0.05)
        self.assertEqual(len(calls), 1)

    def test_clear_forgets_cached_albums(self) -> None:
        calls = []

        def fetch(artist: str, title: str) -> str:
            calls.append(1)
            return "Album"

        lookup = AlbumLookup(fetch)
        lookup.enrich(self.track())
        self.assertTrue(wait_for(lambda: lookup.enrich(self.track()).album == "Album"))
        lookup.clear()
        lookup.enrich(self.track())
        self.assertTrue(wait_for(lambda: len(calls) == 2))


if __name__ == "__main__":
    unittest.main()
