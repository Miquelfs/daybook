import sqlite3
import unittest
from datetime import date

from domains.health.garmin.tails import short_days


class ShortDaysTest(unittest.TestCase):
    def test_days_ending_early_or_missing_are_short(self):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE intraday_stress (date TEXT, time TEXT, level INT)")
        con.executemany("INSERT INTO intraday_stress VALUES (?,?,?)", [
            ("2026-12-13", "23:57", 10),   # full
            ("2026-12-14", "18:02", 10),   # stops early
            ("2026-12-16", "09:00", 10),   # today: never a finished day
        ])
        got = short_days(con, "intraday_stress", 3, date(2026, 12, 16))
        self.assertEqual(got, ["2026-12-14", "2026-12-15"])  # 15th has no rows at all


if __name__ == "__main__":
    unittest.main()
