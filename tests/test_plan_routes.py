"""Template routes: the 312's course rehearsals land on their long rides, survive a rebuild, never clobber."""

import unittest

import domains.training.reflow as rf
from domains.training import plan_routes
from domains.training.plan_templates import TEMPLATES
from domains.training.scheduler import generate_plan, get_discipline
from tests.helpers import plan_db

ALL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _insert_plan(c):
    plan = generate_plan(TEMPLATES["mallorca_312"], "2027-04-24", ALL, start_from="2026-10-19", schedule_all_weeks=True)
    for w in plan["plan"]:
        for s in w["training_sessions"]:
            d = "2027-04-24" if s["type"] == "Race Day" else s["date"]
            c.execute("""INSERT INTO plan_sessions(goal_id, session_date, original_date, week_number, session_type,
                         discipline, duration_min, intensity_zone, is_optional, effective_duration_min, role,
                         structure_json) VALUES(1,?,?,?,?,?,?,?,?,?,?,?)""",
                      (d, d, w["week"], s["type"], get_discipline(s["type"]), s["duration"], s["intensity_zone"],
                       1 if s.get("optional") else 0, s["duration"], s.get("role"), "[]"))


class PlanRoutesTest(unittest.TestCase):
    def setUp(self):
        c = plan_db()
        c.execute("INSERT INTO race_goals(name, race_type, race_date, plan_start_date, available_days, status) "
                  "VALUES('M312','mallorca_312','2027-04-24','2026-10-19',?, 'active')", (",".join(ALL),))
        rf._ensure_columns(c)
        _insert_plan(c)
        self.c = c

    def routed(self):
        return self.c.execute(
            """SELECT p.week_number, p.session_type, p.duration_min, c.name FROM plan_sessions p
               JOIN session_courses c ON c.session_id = p.id ORDER BY p.week_number""").fetchall()

    def test_three_rehearsals_on_their_long_rides(self):
        self.assertEqual(plan_routes.sync(self.c)["attached"], 3)
        rows = self.routed()
        self.assertEqual([(r["week_number"], r["session_type"]) for r in rows],
                         [(14, "Cycling - Long Ride"), (18, "Cycling - Long Ride"), (23, "Cycling - Back-to-back Day 1")])
        self.assertEqual([r["duration_min"] for r in rows], [300, 330, 420])     # the plan's time, not the route model's
        self.assertTrue(all(r["name"].startswith("312 rehearsal") for r in rows))
        self.assertEqual(plan_routes.sync(self.c), {"attached": 0, "dropped": 0})  # idempotent

    def test_routes_parse(self):
        km = [plan_routes.course(s)["km"] for s in ("m312_coast_soller", "m312_mountains", "m312_peak_sim")]
        self.assertTrue(85 < km[0] < 100 and 110 < km[1] < 130 and 160 < km[2] < 180, km)

    def test_rebuild_moves_the_route_to_the_new_rows(self):
        plan_routes.sync(self.c)
        self.c.execute("DELETE FROM plan_sessions WHERE status='pending'")
        _insert_plan(self.c)
        out = plan_routes.sync(self.c)
        self.assertEqual(out, {"attached": 3, "dropped": 3})
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM session_courses").fetchone()[0], 3)

    def test_ridden_and_other_courses_left_alone(self):
        self.c.execute("UPDATE plan_sessions SET status='completed' WHERE week_number=14 AND role='long'")
        self.c.execute("CREATE TABLE IF NOT EXISTS session_courses (session_id INTEGER PRIMARY KEY, name TEXT, "
                       "course_json TEXT NOT NULL, created_at TEXT)")
        self.c.execute("INSERT INTO session_courses (session_id, name, course_json) VALUES (99999, 'Taiwan Stage 1', '{}')")
        self.assertEqual(plan_routes.sync(self.c)["attached"], 2)
        self.assertIsNotNone(self.c.execute("SELECT 1 FROM session_courses WHERE session_id=99999").fetchone())


if __name__ == "__main__":
    unittest.main()
