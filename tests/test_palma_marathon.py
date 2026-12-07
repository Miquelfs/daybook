"""Palma Marathon plan: 25 weeks ending on race day, goal pace fixed at 4:37/km, easy volume by HR."""

import json
import unittest

from domains.training.b_race import render_cue, token_pace_s
from domains.training.plan_templates import TEMPLATES, get_template_key
from domains.training.scheduler import generate_plan

ALL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class PalmaMarathonTest(unittest.TestCase):
    def setUp(self):
        self.t = TEMPLATES[get_template_key("palma_marathon", "balanced")]

    def test_starts_after_the_312_ends_on_race_day(self):
        plan = generate_plan(self.t, "2027-10-17", ALL, start_from="2027-04-26", schedule_all_weeks=True)
        first = min(s["date"] for w in plan["plan"] for s in w["training_sessions"])
        self.assertGreaterEqual(first, "2027-04-26")            # nothing before the 312 is over
        self.assertEqual(len(self.t), 25)
        self.assertTrue(any(s["type"] == "Race Day" for s in plan["plan"][-1]["training_sessions"]))

    def test_goal_pace_is_fixed(self):
        mp = [st for w in self.t for s in w["sessions"] for st in s["structure"]
              if "{pace:s:" in (st.get("cue") or "")]
        self.assertTrue(mp)
        self.assertEqual(token_pace_s(mp[0]["cue"], 274), 277)
        self.assertEqual(token_pace_s(mp[0]["cue"], 260), 277)   # a faster threshold doesn't move the goal
        self.assertIn("4:37/km", render_cue(mp[0]["cue"], 274))

    def test_steps_fill_each_session(self):
        for w in self.t:
            for s in w["sessions"]:
                if s["type"].startswith("Strength"):
                    continue
                tot = sum(st["reps"] * (st["work_min"] + st["rest_min"]) if st["kind"] == "intervals"
                          else st.get("duration_min", 0) for st in s["structure"])
                self.assertLessEqual(abs(tot - s["duration"]), 3, (w["week"], s["type"]))

    def test_checkpoints(self):
        tests = [(w["week"], s["type"]) for w in self.t for s in w["sessions"] if s["type"].startswith("Test")]
        self.assertEqual([wk for wk, _ in tests], [3, 8, 14, 19])
        self.assertIn("half marathon", tests[-1][1])
        json.dumps(self.t)                                       # storable


if __name__ == "__main__":
    unittest.main()
