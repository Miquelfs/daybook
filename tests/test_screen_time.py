"""Screen Time screenshots: OCR words → draft (no AI), app keys and classes, the day's split."""

import sqlite3
import unittest
from datetime import date

from domains.screen_time import classes
from domains.screen_time.screenshot import class_key, draft, parse_date, parse_duration, usage_id

TODAY = date(2026, 12, 4)


def W(text, x0, y0, h=40, cw=20):
    """One OCR word: `cw` px per character, `h` px tall."""
    return {"text": text, "x0": x0, "y0": y0, "x1": x0 + cw * len(text), "y1": y0 + h}


def words(*parts):
    """Several words on one line from a start x ("1h", "2m" → two words with a space)."""
    out = []
    for text, x, y, *rest in parts:
        h = rest[0] if rest else 40
        for t in text.split():
            out.append(W(t, x, y, h))
            x += 20 * len(t) + 14
    return out


def day_view_en():
    """iPhone Day view, 1179 px wide: header, total, category legend, Most Used rows, pickups."""
    w = []
    w += words(("Yesterday", 420, 300))
    w += words(("4h 12m", 60, 420, 110))
    w += words(("Social", 60, 1000), ("Entertainment", 420, 1000), ("Productivity & Finance", 800, 1000, 34))
    w += words(("1h 20m", 60, 1050), ("45m", 420, 1050), ("30m", 800, 1050))
    w += words(("Updated today at 08:12", 300, 1150, 30))
    w += words(("MOST USED", 60, 1300, 30), ("SHOW CATEGORIES", 800, 1300, 30))
    # Name at the top of the row, the time to the right, a bit lower (level with the bar)
    for i, (name, t) in enumerate([("Instagram", "1h 2m"), ("YouTube", "48m"), ("Maps", "25m"),
                                   ("youtube.com", "12m"), ("WhatsApp", "9m")]):
        y = 1380 + i * 150
        w += words((name, 200, y))
        w += words((t, 990, y + 30))
    w += words(("PICKUPS", 60, 2200, 30))
    w += words(("54", 60, 2250, 90))
    return {"width": 1179, "height": 2556, "words": w}


class TestDurations(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(parse_duration("4h 12m"), 252)
        self.assertEqual(parse_duration("1 h 2 min"), 62)
        self.assertEqual(parse_duration("45 min"), 45)
        self.assertEqual(parse_duration("2h"), 120)
        self.assertEqual(parse_duration("30s"), 0.5)
        self.assertEqual(parse_duration("1h 5m >"), 65)

    def test_ocr_digits(self):
        self.assertEqual(parse_duration("lh 2m"), 62)
        self.assertEqual(parse_duration("1h Om"), 60)
        self.assertEqual(parse_duration("Sh 29m"), 329)

    def test_no_space(self):
        self.assertEqual(parse_duration("5h29m"), 329)
        self.assertEqual(parse_duration("29min."), 29)
        self.assertIsNone(parse_duration("is"))

    def test_not_durations(self):
        for t in ("Maps", "08:12", "54", "Most used", "h", "99m"):
            self.assertIsNone(parse_duration(t), t)


class TestKeys(unittest.TestCase):
    def test_app_and_site_share_a_key(self):
        self.assertEqual(class_key("Instagram"), "instagram")
        self.assertEqual(class_key("instagram.com"), "instagram")
        self.assertEqual(class_key("m.youtube.com"), "youtube")
        self.assertEqual(class_key("Twitter"), "x")
        self.assertNotEqual(usage_id("YouTube"), usage_id("youtube.com"))

    def test_dates(self):
        self.assertEqual(parse_date("Yesterday", TODAY), date(2026, 12, 3))
        self.assertEqual(parse_date("Ayer", TODAY), date(2026, 12, 3))
        self.assertEqual(parse_date("Wednesday, 2 December", TODAY), date(2026, 12, 2))
        self.assertEqual(parse_date("2 de desembre", TODAY), date(2026, 12, 2))
        self.assertEqual(parse_date("December 30", TODAY), date(2025, 12, 30))


class TestDraft(unittest.TestCase):
    def test_day_view(self):
        d = draft([day_view_en()], TODAY)
        self.assertEqual(d["date"], "2026-12-03")
        self.assertEqual(d["total_minutes"], 252)
        self.assertEqual(d["pickups"], 54)
        cats = {c["name"]: c["minutes"] for c in d["categories"]}
        self.assertEqual(cats, {"Social": 80, "Entertainment": 45, "Productivity & Finance": 30})
        apps = {a["name"]: a["minutes"] for a in d["apps"]}
        self.assertEqual(apps, {"Instagram": 62, "YouTube": 48, "Maps": 25, "youtube.com": 12, "WhatsApp": 9})
        site = next(a for a in d["apps"] if a["kind"] == "site")
        self.assertEqual(site["key"], "youtube")
        self.assertEqual(d["warnings"], [])

    def test_row_read_as_one_segment(self):
        page = {"width": 1179, "height": 2556,
                "words": words(("4h", 60, 420, 110)) + words(("TikTok 33m", 700, 1400))}
        d = draft([page], TODAY)
        self.assertEqual([(a["name"], a["minutes"]) for a in d["apps"]], [("TikTok", 33)])

    def test_two_screenshots_merge(self):
        second = {"width": 1179, "height": 2556,
                  "words": words(("WhatsApp", 200, 200)) + words(("9m", 990, 230))
                  + words(("Strava", 200, 350)) + words(("7m", 990, 380))}
        d = draft([day_view_en(), second], TODAY)
        names = [a["name"] for a in d["apps"]]
        self.assertEqual(names.count("WhatsApp"), 1)
        self.assertIn("Strava", names)

    def test_spanish(self):
        w = words(("Ayer", 420, 300)) + words(("3 h 5 min", 60, 420, 110))
        w += words(("Redes sociales", 60, 1000)) + words(("1 h 10 min", 60, 1050))
        w += words(("Instagram", 200, 1400)) + words(("50 min", 950, 1430))
        d = draft([{"width": 1179, "height": 2556, "words": w}], TODAY)
        self.assertEqual(d["total_minutes"], 185)
        self.assertEqual(d["categories"], [{"name": "Social", "minutes": 70}])
        self.assertEqual(d["apps"][0]["minutes"], 50)

    def test_total_not_much_bigger(self):
        w = words(("Sunday, 30 November", 300, 300)) + words(("5h29m", 60, 420, 56))
        w += words(("Instagram", 200, 1400)) + words(("50m", 990, 1430))
        d = draft([{"width": 1179, "height": 2556, "words": w}], TODAY)
        self.assertEqual((d["date"], d["total_minutes"]), ("2026-11-30", 329))
        self.assertEqual(d["pages"], [{"words": len(w), "total": True, "apps": 1, "categories": 0,
                                       "date": "2026-11-30"}])

    def test_week_view_and_nothing_found_warn(self):
        w = words(("Daily Average", 60, 300)) + words(("3h", 60, 420, 110))
        d = draft([{"width": 1179, "height": 2556, "words": w}], TODAY)
        self.assertTrue(any("Week view" in x for x in d["warnings"]))
        self.assertTrue(any("No apps" in x for x in d["warnings"]))
        self.assertEqual(d["date"], "2026-12-03")     # assumed yesterday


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
        self.assertEqual((r["productive_minutes"], r["neutral_minutes"], r["distracting_minutes"],
                          r["unsorted_minutes"]), (30, 10, 80, 80))     # 40 unsorted app + 40 unlisted
        classes.set_class(c, "obscure", "productive")
        r = c.execute("SELECT * FROM screen_time").fetchone()
        self.assertEqual((r["productive_minutes"], r["unsorted_minutes"]), (70, 40))
        classes.set_class(c, "instagram", None)        # back to the default
        self.assertEqual(c.execute("SELECT distracting_minutes FROM screen_time").fetchone()[0], 80)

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
        self.assertEqual(c.execute("SELECT distracting_minutes FROM screen_time").fetchone()[0], 50)


if __name__ == "__main__":
    unittest.main()
