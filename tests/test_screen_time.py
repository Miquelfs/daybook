"""Screen Time: app keys and classes, the day's split, what a Claude read costs."""

import sqlite3
import unittest
from types import SimpleNamespace

from domains.screen_time import classes
from domains.screen_time.screenshot import class_key, usage_id
from domains.screen_time.vision import cost_usd

class TestKeys(unittest.TestCase):
    def test_app_and_site_share_a_key(self):
        self.assertEqual(class_key("Instagram"), "instagram")
        self.assertEqual(class_key("instagram.com"), "instagram")
        self.assertEqual(class_key("m.youtube.com"), "youtube")
        self.assertEqual(class_key("Twitter"), "x")
        self.assertNotEqual(usage_id("YouTube"), usage_id("youtube.com"))


def screen_db() -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE screen_time (date TEXT PRIMARY KEY, total_minutes REAL, unlocks INTEGER, top_app TEXT,
            top_app_name TEXT, top_app_minutes REAL, raw_payload TEXT, synced_at TEXT);
        CREATE TABLE screen_app_usage (date TEXT, bundle_id TEXT, app_name TEXT, minutes REAL,
            PRIMARY KEY (date, bundle_id));
    """)
    from infrastructure.db.migrate_screen_time import ensure_extras
    ensure_extras(c)
    return c


class TestSplit(unittest.TestCase):
    def test_split_and_reclassify(self):
        c = screen_db()
        c.execute("INSERT INTO screen_time (date, total_minutes) VALUES ('2026-12-03', 200)")
        for bid, name, m in (("app:instagram", "Instagram", 60), ("site:instagram.com", "instagram.com", 20),
                             ("app:maps", "Maps", 30), ("app:whatsapp", "WhatsApp", 10),
                             ("app:obscure", "Obscure", 40)):
            c.execute("INSERT INTO screen_app_usage (date, bundle_id, app_name, minutes, kind, class_key) "
                      "VALUES ('2026-12-03', ?, ?, ?, 'app', ?)", (bid, name, m, class_key(name)))
        classes.resplit(c)
        r = c.execute("SELECT * FROM screen_time").fetchone()
        # 80 Instagram (app + site) + 40 not listed (deleted apps) = 120 distracting; Obscure unsorted
        self.assertEqual((r["productive_minutes"], r["neutral_minutes"], r["distracting_minutes"],
                          r["unsorted_minutes"]), (30, 10, 120, 40))
        classes.set_class(c, "obscure", "productive")
        r = c.execute("SELECT * FROM screen_time").fetchone()
        self.assertEqual((r["productive_minutes"], r["unsorted_minutes"]), (70, 0))
        classes.set_class(c, "instagram", "neutral")
        self.assertEqual(c.execute("SELECT distracting_minutes FROM screen_time").fetchone()[0], 40)
        classes.set_class(c, "instagram", None)        # back to the default
        self.assertEqual(c.execute("SELECT distracting_minutes FROM screen_time").fetchone()[0], 120)

    def test_legacy_rows_get_keys(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript("""
            CREATE TABLE screen_time (date TEXT PRIMARY KEY, total_minutes REAL, unlocks INTEGER, top_app TEXT,
                top_app_name TEXT, top_app_minutes REAL, raw_payload TEXT, synced_at TEXT);
            CREATE TABLE screen_app_usage (date TEXT, bundle_id TEXT, app_name TEXT, minutes REAL,
                PRIMARY KEY (date, bundle_id));
            INSERT INTO screen_time (date, total_minutes) VALUES ('2026-05-01', 100);
            INSERT INTO screen_app_usage VALUES ('2026-05-01', 'com.burbn.instagram', 'Instagram', 50);
        """)
        from infrastructure.db.migrate_screen_time import ensure_extras
        ensure_extras(c)
        self.assertEqual(c.execute("SELECT class_key FROM screen_app_usage").fetchone()[0], "instagram")
        self.assertEqual(c.execute("SELECT distracting_minutes FROM screen_time").fetchone()[0], 100)  # + 50 unlisted


class TestCost(unittest.TestCase):
    def test_cost(self):
        u = SimpleNamespace(input_tokens=5000, output_tokens=1000, cache_creation_input_tokens=0,
                            cache_read_input_tokens=0)
        self.assertEqual(cost_usd("claude-opus-5-5", u), 0.04)          # 5k × $4/M + 1k × $20/M
        self.assertEqual(cost_usd("claude-haiku-5-5", u), 0.001)
        self.assertIsNone(cost_usd("some-other-model", u))


if __name__ == "__main__":
    unittest.main()
