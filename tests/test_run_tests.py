"""Run benchmarks: threshold from a race, aerobic threshold from the drift test."""

import unittest

from domains.training import run_tests


class RunTestsTest(unittest.TestCase):
    def test_palma_half(self):
        out = run_tests.from_race(21.2, 6000, 179)          # 2026-03-22: 1h40, 179 bpm
        self.assertEqual(out["threshold_hr"], 181)
        self.assertTrue(273 <= out["threshold_pace_s_per_km"] <= 276, out)   # ~4:34–4:36/km

    def test_hour_race_is_the_threshold(self):
        out = run_tests.from_race(13.0, 3600, 182)
        self.assertEqual((out["threshold_hr"], out["threshold_pace_s_per_km"]), (182, 277))

    def test_race_too_short(self):
        with self.assertRaises(ValueError):
            run_tests.from_race(5, 900, 185)

    def _run(self, drift_pct, hr=150.0, warm_min=15, steady_min=60, dt=4.0):
        hrs, sp = [], []
        for _ in range(int(warm_min * 60 / dt)):
            hrs.append(130.0); sp.append(2.6)
        n = int(steady_min * 60 / dt)
        for i in range(n):                     # same HR, pace fades so the 2nd half's EF is drift_pct lower
            hrs.append(hr); sp.append(3.0 * (1 - drift_pct / 100 * (2 if i >= n // 2 else 0) / 2))
        for _ in range(int(120 / dt)):
            hrs.append(140.0); sp.append(2.5)
        return hrs, sp, len(hrs) * dt

    def test_drift_under_5(self):
        hrs, sp, t = self._run(3.0)
        out = run_tests.drift(hrs, sp, t)
        self.assertAlmostEqual(out["decoupling_pct"], 3.0, delta=0.3)
        self.assertEqual(out["aerobic_hr"], 150)
        self.assertGreaterEqual(out["steady_min"], 58)

    def test_drift_over_5_lowers_it(self):
        hrs, sp, t = self._run(9.0)
        out = run_tests.drift(hrs, sp, t)
        self.assertLess(out["aerobic_hr"], 150)
        self.assertGreaterEqual(out["aerobic_hr"], 140)

    def test_drift_too_short(self):
        hrs, sp, t = self._run(2.0, steady_min=25)
        with self.assertRaises(ValueError):
            run_tests.drift(hrs, sp, t)


if __name__ == "__main__":
    unittest.main()
