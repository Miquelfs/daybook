"""Shows & films: 1–5 stars (old 1–10 halved once), watched over a span of days, covers, watched with people."""

import sqlite3
import unittest
from unittest import mock

from domains.shows import store

try:   # the API's models need pydantic (the Pi's venv); the store tests run anywhere
    from infrastructure.api.models.shows import ShowIn, ShowPatch
    from infrastructure.api.routers import shows as router
except ImportError:
    router = None


def _db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    return conn


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.conn = _db()

    def test_old_ratings_become_stars_once(self):
        c = self.conn
        c.execute("""CREATE TABLE shows (id INTEGER PRIMARY KEY, title TEXT NOT NULL, date_watched TEXT, type TEXT,
                     genre TEXT, platform TEXT, companions TEXT, rating_mf INTEGER, rating_ad INTEGER, notes TEXT,
                     created_at TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT '')""")
        for t, r in (("A", 10), ("B", 7), ("C", 1), ("D", None)):
            c.execute("INSERT INTO shows (title, rating_mf) VALUES (?, ?)", (t, r))
        store.ensure(c)
        store.ensure(c)       # a second startup changes nothing
        got = {r["title"]: r["rating_mf"] for r in c.execute("SELECT title, rating_mf FROM shows")}
        self.assertEqual(got, {"A": 5, "B": 4, "C": 1, "D": None})

    def test_cover_sources_by_type(self):
        calls = []

        def wiki(title, kind):
            calls.append("wiki")
            return None

        def tv(title):
            calls.append("tv")
            return None
        with mock.patch.object(store, "_wikipedia", wiki), mock.patch.object(store, "_tvmaze", tv), \
                mock.patch.object(store.time, "sleep", lambda _s: None):
            self.assertIsNone(store.fetch_cover_url("Some film", "movie"))
            self.assertEqual(calls, ["wiki"])            # a film never takes a series' poster
            calls.clear()
            store.fetch_cover_url("Some series", "show")
            self.assertEqual(calls, ["tv", "wiki"])

    def test_a_failed_lookup_is_retried_later(self):
        store.ensure(self.conn)
        self.conn.execute("INSERT INTO shows (title, type) VALUES ('Film', 'movie')")

        def down(title, kind):
            raise OSError("429")
        with mock.patch.object(store, "_wikipedia", down), mock.patch.object(store.time, "sleep", lambda _s: None):
            store.backfill_covers(self.conn)
        self.assertEqual(self.conn.execute("SELECT cover_checked FROM shows").fetchone()[0], 0)

    def test_infobox_poster_file(self):
        self.assertEqual(store._infobox_image("{{Infobox film\n| name = X\n| image = Dune Part Two poster.jpeg\n| alt = y"),
                         "Dune Part Two poster.jpeg")
        self.assertEqual(store._infobox_image("| image = [[File:A b.png|220px]]"), "A b.png")
        self.assertIsNone(store._infobox_image("| image = \n| caption = x"))

    def test_backfill_tries_each_title_once(self):
        store.ensure(self.conn)
        self.conn.execute("INSERT INTO shows (title, type) VALUES ('Nope', 'movie')")
        with mock.patch.object(store, "fetch_cover_url", lambda t, k: None), \
                mock.patch.object(store.time, "sleep", lambda _s: None):
            self.assertEqual(store.backfill_covers(self.conn), 1)
            self.assertEqual(store.backfill_covers(self.conn), 0)

    def test_watched_together_on_a_person(self):
        from domains.plans import people
        store.ensure(self.conn)
        self.conn.execute("INSERT INTO shows (title, date_watched, companions) VALUES ('Dune', '2026-12-01', 'Adri Puig, Mum')")
        self.conn.execute("INSERT INTO shows (title, date_watched, companions) VALUES ('Solo', '2026-12-02', NULL)")
        from datetime import date
        t = people._together(self.conn, "Adri Puig", 1, date(2026, 12, 16))
        self.assertEqual([s["title"] for s in t["shows"]], ["Dune"])



@unittest.skipIf(router is None, "needs pydantic (the API's venv)")
class RouterTest(unittest.TestCase):
    def setUp(self):
        self.conn = _db()
        p = mock.patch.object(router, "_cover_later", lambda _id: None)   # no network, no threads
        p.start()
        self.addCleanup(p.stop)

    def test_a_title_watched_over_days_shows_on_each(self):
        router.create_show(ShowIn(title="Long film", date_started="2026-12-10", date_watched="2026-12-12",
                                  rating_mf=4), conn=self.conn)
        router.create_show(ShowIn(title="One night", date_watched="2026-12-11"), conn=self.conn)
        on = lambda d: sorted(s.title for s in router.list_shows(year=None, date=d, type=None, genre=None, platform=None, conn=self.conn))
        self.assertEqual(on("2026-12-10"), ["Long film"])
        self.assertEqual(on("2026-12-11"), ["Long film", "One night"])
        self.assertEqual(on("2026-12-12"), ["Long film"])
        self.assertEqual(on("2026-12-13"), [])

    def test_stars_only_up_to_five(self):
        with self.assertRaises(Exception):
            ShowIn(title="x", rating_mf=8)

    def test_patch_clears_with_empty_and_null(self):
        s = router.create_show(ShowIn(title="Film", date_started="2026-12-01", date_watched="2026-12-02",
                                      rating_mf=3, notes="meh"), conn=self.conn)
        out = router.update_show(s.id, ShowPatch(date_started="", rating_mf=None, notes=""), conn=self.conn)
        self.assertIsNone(out.date_started)
        self.assertIsNone(out.rating_mf)
        self.assertIsNone(out.notes)
        self.assertEqual(out.title, "Film")


if __name__ == "__main__":
    unittest.main()
