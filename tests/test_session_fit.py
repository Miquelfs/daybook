"""A session's steps always add up to its minutes — by design, never a filler — and the plan never drops a rep."""

import json
import sqlite3
import unittest

from domains.training import session_fit as sf
from domains.training.plan_templates import TEMPLATES

LIVE = ("mallorca_312", "palma_marathon")


def sessions(name):
    for w in TEMPLATES[name]:
        for s in w.get("sessions", w.get("training_sessions", [])):
            st = s.get("structure") or []
            if st and all(x.get("kind") in ("steady", "intervals") for x in st):
                yield s


def reps(st):
    return sum(x.get("reps") or 1 for x in st if x.get("kind") == "intervals")


class TemplateTest(unittest.TestCase):
    def test_every_session_is_as_long_as_its_steps(self):
        for name in LIVE:
            for s in sessions(name):
                self.assertGreaterEqual(s["duration"], sf.total(s["structure"]), (name, s["type"]))

    def test_exact_at_any_length(self):
        for name in LIVE:
            for s in sessions(name):
                for k in (1.0, 1.1, 0.8, 1.25):
                    eff = max(10, round(s["duration"] * k))
                    st = sf.fit(s["structure"], eff, s["type"], "running" if s["type"].startswith("Run") else "cycling")
                    if sf.needed(s["structure"]) <= eff or reps(s["structure"]) > 1:
                        self.assertEqual(round(sf.total(st)), eff, (name, s["type"], k))
                    if k >= 1.0:
                        self.assertEqual(reps(st), reps(s["structure"]), (name, s["type"], k))   # longer never drops work


class FitTest(unittest.TestCase):
    SS = [{"kind": "steady", "label": "Warm-up", "duration_min": 15, "zone": "Z1"},
          {"kind": "intervals", "label": "4× 15min sweet spot", "reps": 4, "work_min": 15, "rest_min": 5,
           "work_zone": "Z3", "rest_zone": "Z2"},
          {"kind": "steady", "label": "Cool-down", "duration_min": 10, "zone": "Z1"}]

    def test_threshold_88(self):
        from domains.training.plan_templates.mallorca_312 import threshold
        t = threshold(2, 15, 80)
        st = sf.fit(t["structure"], 88, t["type"], "cycling")
        self.assertEqual([(x["label"], sf.step_min(x)) for x in st],
                         [("Warm-up", 20), ("2× 15min threshold", 40), ("Aerobic block", 18), ("Cool-down", 10)])

    def test_cut_trims_ends_before_work(self):
        st = sf.fit(self.SS, 95, "Cycling - Sweet Spot (trainer)", "cycling")
        self.assertEqual([sf.step_min(x) for x in st], [10, 80, 5])
        self.assertEqual(st[1]["reps"], 4)

    def test_small_extra_goes_to_the_cool_down_once_warm(self):
        st = sf.fit(self.SS, 113, "Cycling - Sweet Spot (trainer)", "cycling")
        self.assertEqual([sf.step_min(x) for x in st], [20, 80, 13])


class RepairTest(unittest.TestCase):
    def test_lengthens_short_sessions_once(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE race_goals (id INTEGER PRIMARY KEY, volume_factor REAL)")
        c.execute("""CREATE TABLE plan_sessions (id INTEGER PRIMARY KEY, goal_id INT, status TEXT, discipline TEXT,
                     duration_min INT, effective_duration_min INT, eff_override INT, structure_json TEXT)""")
        c.execute("INSERT INTO race_goals VALUES (1, 1.1)")
        st = json.dumps(FitTest.SS)
        c.execute("INSERT INTO plan_sessions VALUES (1, 1, 'pending', 'cycling', 90, 99, NULL, ?)", (st,))
        c.execute("INSERT INTO plan_sessions VALUES (2, 1, 'pending', 'cycling', 90, 60, NULL, ?)", (st,))   # window cut
        c.execute("INSERT INTO plan_sessions VALUES (3, 1, 'completed', 'cycling', 90, 99, NULL, ?)", (st,))
        self.assertEqual(sf.repair(c), 2)
        rows = {r["id"]: (r["duration_min"], r["effective_duration_min"]) for r in c.execute("SELECT * FROM plan_sessions")}
        self.assertEqual(rows, {1: (105, 116), 2: (105, 60), 3: (90, 99)})
        self.assertEqual(sf.repair(c), 0)


if __name__ == "__main__":
    unittest.main()
