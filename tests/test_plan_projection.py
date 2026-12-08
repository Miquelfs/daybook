"""Race-day fitness at the share of the plan you actually ride."""

import unittest
from datetime import date, timedelta

import domains.training.reflow as rf
from domains.training import fitness_summary as fs
from domains.training import plan_projection as pp
from tests.helpers import plan_db

TODAY = date(2026, 12, 9)


class ProjectionTest(unittest.TestCase):
    def setUp(self):
        c = plan_db()
        c.execute("INSERT INTO race_goals(name, race_type, race_date, plan_start_date, available_days, status) "
                  "VALUES('M312','mallorca_312','2027-04-24','2026-10-19','', 'active')")
        rf._ensure_columns(c)
        c.execute("CREATE TABLE training_load_daily (date TEXT, sport TEXT, daily_tss REAL, ctl REAL, atl REAL, "
                  "tsb REAL, ramp_rate REAL)")
        c.execute("INSERT INTO training_load_daily VALUES ('2026-12-08','combined',90,55.8,73.2,-17,6)")

        def add(d, typ, mins, zone, status="pending", role="easy", note=None):
            c.execute("""INSERT INTO plan_sessions(goal_id, session_date, original_date, week_number, session_type,
                         discipline, duration_min, intensity_zone, is_optional, effective_duration_min, status, role,
                         schedule_note) VALUES(1,?,?,1,?,?,?,?,0,?,?,?,?)""",
                      (d, d, typ, "cycling", mins, zone, mins, status, role, note))
        # the past: a long ride done, a key done, a spin skipped, one replaced by the tour
        add("2026-11-01", "Cycling - Long Ride", 300, "Z2", "completed", "long")
        add("2026-11-03", "Cycling - Threshold (trainer)", 90, "Z4", "completed", "key")
        add("2026-11-04", "Cycling - Recovery Spin", 60, "Z1", "skipped")
        add("2026-11-05", "Cycling - Zone 2 Ride", 90, "Z2", "displaced", note="No bike: Taiwan")
        # the future: 12 h a week of Z2 until the race
        d = TODAY
        while d < date(2027, 4, 24):
            add(d.isoformat(), "Cycling - Zone 2 Ride", 103, "Z2")
            d += timedelta(days=1)
        add("2027-04-24", "Race - Mallorca 312", 720, "Z2", role="race")
        self.c = c

    def test_done_weighs_by_load_and_ignores_replaced(self):
        d = pp.done(self.c, 1, TODAY)
        self.assertEqual(d["sessions"], [2, 3])
        self.assertEqual(d["long"], [1, 1])
        self.assertEqual(d["key"], [1, 1])
        self.assertGreater(d["rate"], 0.9)                  # the skipped spin is light

    def test_scenarios_rank_and_target(self):
        p = pp.project(self.c, 1, 70, TODAY)
        eves = [r["race_eve"] for r in p["scenarios"]]
        self.assertEqual(eves, sorted(eves, reverse=True))
        self.assertEqual(p["scenarios"][0]["share"], 1.0)
        self.assertTrue(any(r["yours"] for r in p["scenarios"]))
        self.assertIsNotNone(p["needed_share"])
        self.assertLess(p["needed_share"], 1.0)
        need = pp._run(55.8, 73.2, TODAY, date(2027, 4, 24), pp._daily_plan(self.c, 1, TODAY, date(2027, 4, 24)),
                       p["needed_share"])
        self.assertGreaterEqual(need["race_eve"], 70)

    def test_taper_alternative(self):
        p = pp.project(self.c, 1, 70, TODAY)
        t = p["taper"]
        self.assertEqual((t["mode"], t["alt_mode"]), ("standard", "light"))
        self.assertGreaterEqual(t["alt"]["race_eve"], t["now"]["race_eve"])      # lighter keeps more fitness
        self.assertLessEqual(t["alt"]["form"], t["now"]["form"])

    def test_summary_uses_the_plan_not_the_ramp(self):
        g = fs.summary(self.c, TODAY)["goal"]
        self.assertIn("plan", g)
        yours = next(r for r in g["plan"]["scenarios"] if r["yours"])
        self.assertEqual(g["projected_fitness"], yours["race_eve"])
        self.assertLess(g["projected_fitness"], 120)       # not the 4-week ramp carried on for 19 weeks


if __name__ == "__main__":
    unittest.main()
