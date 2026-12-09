"""Home labels on the day map, and where you slept (On this day)."""

import json
import sqlite3
import unittest
from unittest import mock

from domains.locations import locations_query as lq
from tests.helpers import tmpdir

HOME = ("Casa Barcelona Pares", 41.38745, 2.14625, 0.07)
CERDANYOLA = (41.4917, 2.1406)


def pt(lat, lng, t):
    return {"lat": lat, "lng": lng, "time": t}


class PlacesTest(unittest.TestCase):
    def setUp(self):
        d = tmpdir()
        self.L, self.D = d / "locations.db", d / "daybook.db"
        c = sqlite3.connect(self.L)
        c.executescript("""
            CREATE TABLE tracks (id INTEGER PRIMARY KEY, date TEXT, segment_start TEXT, segment_end TEXT,
                points_json TEXT, geocode_name TEXT, geocode_city TEXT, geocode_country TEXT, passing INTEGER);
            CREATE TABLE visits (date TEXT, start_time TEXT, end_time TEXT, semantic_type TEXT, place_id TEXT,
                lat REAL, lng REAL);
            CREATE TABLE place_names (place_id TEXT, name TEXT, city TEXT, country TEXT);
        """)
        self.c = c
        sqlite3.connect(self.D).close()
        self.patches = [mock.patch.object(lq, "_DB", self.L), mock.patch.object(lq, "_DAYBOOK_DB", self.D),
                        mock.patch.object(lq, "_home_places", lambda: (HOME,))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def track(self, date, start, end, pts, name=None, city="Barcelona", passing=0):
        self.c.execute("INSERT INTO tracks (date, segment_start, segment_end, points_json, geocode_name, "
                       "geocode_city, geocode_country, passing) VALUES (?,?,?,?,?,?,?,?)",
                       (date, start, end, json.dumps(pts), name, city, "España", passing))
        self.c.commit()

    def test_leaving_home_is_not_home_and_the_name_sits_where_it_was_geocoded(self):
        # an old 2-hour Timeline block: first point at home, then the drive to Cerdanyola
        pts = [pt(HOME[1], HOME[2], "2016-02-08T12:00:00Z")] + \
              [pt(41.40 + i * 0.01, 2.145, f"2016-02-08T12:{10 + i}:00Z") for i in range(9)] + \
              [pt(*CERDANYOLA, "2016-02-08T13:59:00Z")]
        self.track("2016-02-08", "2016-02-08T12:00:00Z", "2016-02-08T14:00:00Z", pts, name="Carrer X")
        seg = lq.tracks_for_date("2016-02-08")[0]
        self.assertEqual(seg["place_name"], "Carrer X")
        self.assertIsNone(seg["semantic_type"])
        mid = pts[len(pts) // 2]
        self.assertEqual(seg["anchor"], [mid["lng"], mid["lat"]])

    def test_a_stay_at_home_is_home_and_drawn_at_home(self):
        pts = [pt(HOME[1] + 0.0002, HOME[2], f"2016-02-08T20:{i:02d}:00Z") for i in range(5)] + \
              [pt(41.40, 2.16, "2016-02-08T21:59:00Z")]                   # left at the end
        self.track("2016-02-08", "2016-02-08T20:00:00Z", "2016-02-08T22:00:00Z", pts)
        seg = lq.tracks_for_date("2016-02-08")[0]
        self.assertEqual((seg["place_name"], seg["semantic_type"]), ("Casa Barcelona Pares", "Home"))
        self.assertEqual(seg["anchor"], [HOME[2], HOME[1]])

    def test_slept_at_home_or_in_a_city(self):
        self.track("2016-02-08", "2016-02-08T08:00:00Z", "2016-02-08T10:00:00Z", [pt(*CERDANYOLA, "t")],
                   city="Cerdanyola del Vallès")
        self.track("2016-02-08", "2016-02-08T22:00:00Z", "2016-02-08T23:59:00Z",
                   [pt(41.40, 2.16, "a"), pt(HOME[1] + 0.001, HOME[2], "b")])    # 110 m: night drift
        self.track("2017-02-08", "2017-02-08T22:00:00Z", "2017-02-08T23:00:00Z", [pt(39.57, 2.65, "a")],
                   city="Palma de Mallorca")
        self.track("2017-02-08", "2017-02-08T23:10:00Z", "2017-02-08T23:20:00Z", [pt(39.6, 2.7, "a")],
                   passing=1)                                                 # driven past: not the night
        s = lq.slept_at(["2016-02-08", "2017-02-08", "2018-02-08"])
        self.assertEqual(s["2016-02-08"], {"place": "Casa Barcelona Pares", "city": "Barcelona",
                                           "country": "España", "home": True})
        self.assertEqual((s["2017-02-08"]["place"], s["2017-02-08"]["home"]), ("Palma", False))
        self.assertNotIn("2018-02-08", s)


if __name__ == "__main__":
    unittest.main()
