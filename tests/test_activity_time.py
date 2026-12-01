"""Court / gym sessions count their whole duration; rides and runs keep moving time."""

import sqlite3
import unittest

from domains.health import activity_time as at


class ActivityTimeTest(unittest.TestCase):
    def test_which_sports(self):
        for t in ("tennis_v2", "padel", "strength_training", "stop_watch", "yoga", "indoor_cardio", "soccer"):
            self.assertTrue(at.uses_elapsed(t), t)
        for t in ("cycling", "road_biking", "running", "trail_running", "walking", "lap_swimming", "indoor_cycling"):
            self.assertFalse(at.uses_elapsed(t), t)

    def test_what_is_stored(self):
        self.assertIsNone(at.moving_or_none("tennis_v2", 4416))       # the 1 h 43 match read as 1 h 14
        self.assertEqual(at.moving_or_none("cycling", 3600.4), 3600)
        self.assertIsNone(at.moving_or_none("cycling", 0))

    def test_repair_clears_stored_moving_time_once(self):
        c = sqlite3.connect(":memory:")
        c.execute("CREATE TABLE activities (id TEXT, date TEXT, activity_type TEXT, duration_seconds REAL, "
                  "moving_time_seconds REAL, avg_power_watts REAL, avg_heart_rate REAL)")
        c.executemany("INSERT INTO activities VALUES (?,?,?,?,?,NULL,NULL)", [
            ("t", "2026-11-30", "tennis_v2", 6228, 4416), ("r", "2026-11-30", "cycling", 3700, 3600)])
        self.assertEqual(at.repair(c, log=lambda m: None), 1)
        self.assertEqual(c.execute("SELECT moving_time_seconds FROM activities WHERE id='t'").fetchone()[0], None)
        self.assertEqual(c.execute("SELECT moving_time_seconds FROM activities WHERE id='r'").fetchone()[0], 3600)
        self.assertEqual(at.repair(c, log=lambda m: None), 0)


if __name__ == "__main__":
    unittest.main()
