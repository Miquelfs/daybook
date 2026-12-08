"""Trainer-app rides (MyWhoosh) as activities without the watch."""

import gzip
import json
import sqlite3
import unittest
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from domains.health import trainer_import as ti
from domains.training.autolink import autolink_sessions
from tests.helpers import ROOT, plan_db
from tests.test_fit_import import fit_bytes, hr_curve

TZ = "Europe/Madrid"
TS0 = 1_792_768_198          # 2026-10-23 ~17:09 Madrid


def ride(start=TS0, secs=1800, pw=200):
    return fit_bytes([(start + s, hr_curve(s), 90, s * 8.0, pw) for s in range(secs)])


def db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript((ROOT / "infrastructure/db/schema.sql").read_text())
    c.execute("PRAGMA foreign_keys=OFF")
    return c


class ImportTest(unittest.TestCase):
    def setUp(self):
        self.c = db()

    def test_creates_an_indoor_activity_from_the_file(self):
        res = ti.import_fit(self.c, ride(), "MyWhoosh_Threshold.fit", TZ)
        self.assertEqual(res["status"], "created")
        self.assertEqual(res["date"], "2026-10-23")
        a = self.c.execute("SELECT * FROM activities WHERE id=?", (res["activity_id"],)).fetchone()
        self.assertEqual((a["source"], a["activity_type"]), ("trainer", "indoor_cycling"))
        self.assertEqual(a["avg_power_watts"], 200)
        self.assertEqual(a["duration_seconds"], 1800)
        self.assertEqual(a["name"], "MyWhoosh Threshold")
        self.assertTrue(a["start_time"].startswith("2026-10-23 "))
        kinds = {r[0] for r in self.c.execute("SELECT stream_type FROM activity_streams WHERE activity_id=?",
                                              (res["activity_id"],))}
        self.assertTrue({"directpower", "directheartrate", "sumduration"} <= kinds)

    def test_gzipped_and_twice_is_one_activity(self):
        a = ti.import_fit(self.c, gzip.compress(ride()), "r.fit.gz", TZ)
        b = ti.import_fit(self.c, ride(), "r.fit", TZ)
        self.assertEqual(b["status"], "exists")
        self.assertEqual(a["activity_id"], b["activity_id"])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM activities").fetchone()[0], 1)

    def test_too_short(self):
        with self.assertRaises(ValueError):
            ti.import_fit(self.c, ride(secs=90), "r.fit", TZ)

    def _watch(self, start=TS0, secs=1800):
        self.c.execute("""INSERT INTO activities (id, date, source, activity_type, name, start_time, duration_seconds,
                          raw_payload) VALUES ('garmin_9','2026-10-23','garmin','indoor_cycling','Indoor',?,?,'{}')""",
                       (datetime.fromtimestamp(start, timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), secs))   # startTimeGMT
        secs_l = list(range(0, secs, 3))
        for k, v in {"sumduration": [float(s) for s in secs_l],
                     "directtimestamp": [(start + s) * 1000.0 for s in secs_l],
                     "directheartrate": [float(hr_curve(s)) for s in secs_l]}.items():
            self.c.execute("INSERT INTO activity_streams VALUES ('garmin_9',?,?)", (k, json.dumps(v)))
        self.c.execute("INSERT INTO athlete_zones (valid_from, sport, max_hr, threshold_hr, ftp_w, zones_json) "
                       "VALUES ('2026-01-01','ride',190,173,250,'[]')")

    def test_watch_recorded_it_too_merges(self):
        self._watch()
        res = ti.import_fit(self.c, ride(), "r.fit", TZ)
        self.assertEqual((res["status"], res["activity_id"]), ("merged", "garmin_9"))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM activities").fetchone()[0], 1)
        self.assertEqual(self.c.execute("SELECT avg_power_watts FROM activities").fetchone()[0], 200)

    def test_watch_copy_arriving_later_takes_over(self):
        self.c.execute("ALTER TABLE activities ADD COLUMN user_notes TEXT")     # added by a migration
        self.c.execute("ALTER TABLE activities ADD COLUMN user_rating INTEGER")
        res = ti.import_fit(self.c, ride(), "r.fit", TZ)
        self.c.execute("UPDATE activities SET user_notes='legs ok' WHERE id=?", (res["activity_id"],))
        self._watch()
        self.assertEqual(ti.reconcile(self.c, TZ, days=10000), [(res["activity_id"], "garmin_9")])
        rows = self.c.execute("SELECT id, user_notes, avg_power_watts FROM activities").fetchall()
        self.assertEqual([(r["id"], r["user_notes"], r["avg_power_watts"]) for r in rows], [("garmin_9", "legs ok", 200)])
        self.assertEqual(self.c.execute("SELECT status, activity_id FROM trainer_imports").fetchone()[:],
                         ("merged", "garmin_9"))


class FakeIcu:
    def __init__(self, acts, files):
        self.acts, self.files, self.got = acts, files, []

    def activities(self, oldest, newest):
        return self.acts

    def file(self, i):
        self.got.append(i)
        if i not in self.files:
            raise RuntimeError("HTTP 404")
        return self.files[i]


class PullTest(unittest.TestCase):
    def test_takes_trainer_rides_once_and_retries_failures(self):
        c = db()
        acts = [{"id": "i1", "type": "VirtualRide", "source": "UPLOAD", "name": "MyWhoosh ride"},
                {"id": "i2", "type": "Ride", "source": "GARMIN_CONNECT"},
                {"id": "i3", "type": "Run", "source": "UPLOAD"},
                {"id": "i4", "type": "VirtualRide", "source": "UPLOAD"}]
        icu = FakeIcu(acts, {"i1": ride()})
        out = ti.pull(c, icu, TZ, today=date(2026, 10, 24), log=lambda m: None)
        self.assertEqual([r["status"] for r in out], ["created"])
        self.assertEqual(icu.got, ["i1", "i4"])
        icu.got = []
        ti.pull(c, icu, TZ, today=date(2026, 10, 24), log=lambda m: None)
        self.assertEqual(icu.got, ["i4"])                    # i1 done; the failed one tried again
        self.assertEqual(c.execute("SELECT error FROM trainer_imports WHERE origin_id='i4'").fetchone()[0], "HTTP 404")


class AutolinkCompletedTest(unittest.TestCase):
    def test_a_session_ticked_done_gets_the_ride(self):
        c = plan_db()
        c.execute("CREATE TABLE activities (id TEXT, date TEXT, source TEXT, activity_type TEXT, "
                  "moving_time_seconds INT, duration_seconds INT, strava_id TEXT)")
        c.execute("INSERT INTO race_goals(name, race_type, race_date, plan_start_date, available_days, status) "
                  "VALUES('M','mallorca_312','2027-04-24','2026-10-19','', 'active')")
        c.execute("""INSERT INTO plan_sessions(goal_id, session_date, original_date, week_number, session_type,
                     discipline, duration_min, intensity_zone, is_optional, status)
                     VALUES(1,'2026-12-08','2026-12-08',8,'Cycling - Threshold (trainer)','cycling',88,'Z4',0,'completed')""")
        c.execute("INSERT INTO activities VALUES ('trainer_x','2026-12-08','trainer','indoor_cycling',5200,5300,NULL)")
        self.assertEqual(autolink_sessions(c, on_date="2026-12-08"), 1)
        r = c.execute("SELECT status, completed_activity_id, auto_matched FROM plan_sessions").fetchone()
        self.assertEqual(r[:], ("completed", "trainer_x", 0))


if __name__ == "__main__":
    unittest.main()
