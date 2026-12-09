"""Life in weeks: a 100-year grid, ongoing periods coloured up to now."""

import sqlite3
import unittest
from datetime import date, timedelta

from tests.helpers import ROOT

try:
    from infrastructure.api.routers.life import LIFE_YEARS, get_grid
except ImportError:                       # FastAPI not installed (Mac) — router tests skip
    get_grid = None


@unittest.skipIf(get_grid is None, "FastAPI not installed")
class GridTest(unittest.TestCase):
    def setUp(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript((ROOT / "infrastructure/db/schema.sql").read_text())
        c.execute("INSERT INTO user_profile (id, birthdate) VALUES (1, '1997-03-11')")
        c.execute("INSERT INTO life_periods (label, category, layer, color, start_date, end_date) "
                  "VALUES ('Palma', 'location', 'main', 'red-500', ?, NULL)",
                  ((date.today() - timedelta(days=400)).isoformat(),))
        self.c = c

    def test_hundred_years(self):
        g = get_grid(self.c)
        self.assertEqual(LIFE_YEARS, 100)
        self.assertEqual(len(g.cells), 100 * 52)
        self.assertEqual(max(c.row for c in g.cells), 99)

    def test_an_ongoing_period_colours_last_week_and_this_one(self):
        cells = get_grid(self.c).cells
        i = next(i for i, c in enumerate(cells) if c.is_current)
        self.assertTrue(cells[i - 1].is_past)
        self.assertEqual([p.label for p in cells[i - 1].periods], ["Palma"])      # was black
        self.assertEqual([p.label for p in cells[i].periods], ["Palma"])
        self.assertEqual(cells[i + 1].periods, [])                                  # the future stays open


if __name__ == "__main__":
    unittest.main()
