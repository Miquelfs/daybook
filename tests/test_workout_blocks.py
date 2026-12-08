"""Trainer rides read block by block, and the prescribed steps are the ones MyWhoosh got."""

import json
import random
import unittest

from domains.health import workout_blocks as wb
from domains.health.garmin.workout_push import prescribed
from domains.training.plan_templates.mallorca_312 import threshold


def _ride(parts, start_pad=0, seed=1):
    """1 Hz power / HR / cadence for [(secs, watts), …], with ERG-like noise."""
    rnd = random.Random(seed)
    pw, hr = [], []
    for secs, w in [(start_pad, 100)] * bool(start_pad) + parts:
        for _ in range(secs):
            pw.append(max(0, w + rnd.gauss(0, 6)))
            hr.append(90 + w * 0.2)
    n = len(pw)
    return {"pw": pw, "hr": hr, "cad": [85] * n}, [True] * n


def _session():
    s = threshold(2, 15, 88)
    return {"id": 1, "discipline": "cycling", "session_type": s["type"], "intensity_zone": s["intensity_zone"],
            "duration_min": 88, "effective_duration_min": 88, "structure_json": json.dumps(s["structure"])}


# 8 Dec 2026, MyWhoosh "312 · Threshold 88'": cool-down skipped
TODAY = [(15 * 60, 120), (15 * 60, 250), (5 * 60, 166), (15 * 60, 250), (28 * 60, 164)]


class BlocksTest(unittest.TestCase):
    def test_reads_the_trainer_workout(self):
        s1, mv = _ride(TODAY)
        b = wb.blocks(s1["pw"], mv, s1["hr"], s1["cad"], 250)
        self.assertEqual([x["zone"] for x in b], ["Z1", "Z4", "Z2", "Z4", "Z2"])
        self.assertEqual([round(x["secs"] / 60) for x in b], [15, 15, 5, 15, 28])
        self.assertEqual([x["avg_w"] for x in b][1], 250)


class PrescribedTest(unittest.TestCase):
    def test_lists_what_mywhoosh_got(self):
        st = prescribed(_session())
        mins = [s.get("duration_min") or s["reps"] * (s["work_min"] + s["rest_min"]) for s in st]
        self.assertEqual(sum(mins), 88)                                   # not 65
        self.assertEqual([s["label"] for s in st][-2:], ["Endurance", "Cool-down"])

    def test_steps_against_the_ride(self):
        s1, mv = _ride(TODAY)
        out = wb.steps(wb.plan_steps(_session()), s1, mv, 250, "ride")
        rows = out["rows"]
        self.assertEqual([r["status"] for r in rows], ["done"] * 6 + ["skipped"])
        self.assertEqual(rows[-1]["label"], "Cool-down")
        self.assertEqual((out["work_done"], out["work_planned"]), (2, 2))
        self.assertEqual(out["work"]["verdict"], "on")
        self.assertEqual(out["work"]["avg_w"], 250)

    def test_slides_a_recording_started_early(self):
        s1, mv = _ride(TODAY, start_pad=90)
        out = wb.steps(wb.plan_steps(_session()), s1, mv, 250, "ride")
        self.assertEqual(out["offset_s"], 90)
        self.assertEqual(out["work"]["verdict"], "on")


if __name__ == "__main__":
    unittest.main()
