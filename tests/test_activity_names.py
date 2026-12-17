"""Renaming an activity: your name sticks through a Garmin resync; clearing it goes back to Garmin's."""

import sqlite3
import unittest

from domains.health import activity_names as names


class ActivityNamesTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("CREATE TABLE activities (id TEXT PRIMARY KEY, name TEXT)")
        self.conn.execute("INSERT INTO activities VALUES ('garmin_1', 'Barcelona Cycling')")

    def name(self):
        return self.conn.execute("SELECT name FROM activities WHERE id='garmin_1'").fetchone()[0]

    def test_rename_and_back(self):
        self.assertEqual(names.rename(self.conn, "garmin_1", "  Girona – Barcelona  "), "Girona – Barcelona")
        self.assertEqual(self.name(), "Girona – Barcelona")
        self.assertEqual(names.original(self.conn, "garmin_1"), "Barcelona Cycling")
        names.rename(self.conn, "garmin_1", "Sant Pere loop")           # a second rename keeps Garmin's original
        self.assertEqual(names.original(self.conn, "garmin_1"), "Barcelona Cycling")
        names.rename(self.conn, "garmin_1", "")
        self.assertEqual(self.name(), "Barcelona Cycling")
        self.assertIsNone(names.original(self.conn, "garmin_1"))

    def test_survives_a_resync(self):
        names.rename(self.conn, "garmin_1", "Girona – Barcelona")
        self.conn.execute("INSERT OR REPLACE INTO activities VALUES ('garmin_1', 'Girona Cycling')")   # force resync
        self.assertEqual(names.reapply(self.conn), 1)
        self.assertEqual(self.name(), "Girona – Barcelona")
        self.assertEqual(names.original(self.conn, "garmin_1"), "Girona Cycling")
        self.assertEqual(names.reapply(self.conn), 0)

    def test_unknown_activity(self):
        with self.assertRaises(KeyError):
            names.rename(self.conn, "nope", "x")


if __name__ == "__main__":
    unittest.main()
