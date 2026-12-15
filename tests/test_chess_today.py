"""Chess D5/D6: Lichess puzzle sync, the day's checklist that ticks itself, the training streak,
and "Puzzles first" in the pre-game check. No network: a fake Lichess answers."""

import json
import unittest
from datetime import date, datetime, timezone
from unittest import mock

from domains.chess import gate, today
from domains.chess.sources import lichess
from tests.test_chess import GateTest, db

WED = date(2026, 12, 16)


def ms(s):
    return int(datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp() * 1000)


def entry(pid, when, themes=("hangingPiece",), win=True, rating=1400):
    return {"date": ms(when), "win": win, "puzzle": {"id": pid, "rating": rating, "themes": list(themes),
                                                     "fen": "", "lastMove": "", "plays": 1, "solution": []}}


class FakeLichess:
    def __init__(self, entries, rating=1474, status=200):
        self.entries, self.rating, self.status, self.calls = entries, rating, status, []

    def __call__(self, url, headers):
        self.calls.append((url, headers.get("Authorization")))
        if self.status != 200:
            return self.status, b""
        if "/puzzle/activity" in url:
            since = int(url.split("since=")[1])
            return 200, "\n".join(json.dumps(e) for e in self.entries if e["date"] >= since).encode()
        return 200, json.dumps({"perfs": {"puzzle": {"rating": self.rating}}}).encode()


def puzzles(n, day="2026-12-16", start_min=0, theme="hangingPiece"):
    return [entry(f"{day}-{i}", f"{day} 08:{start_min + i:02d}", themes=(theme,)) for i in range(n)]


class LichessSyncTest(unittest.TestCase):
    def test_sync_stores_rounds_rating_and_is_idempotent(self):
        con = db()
        fake = FakeLichess(puzzles(3))
        out = lichess.sync(con, lichess.Client("tok", opener=fake), daybook=None, today=WED)
        self.assertEqual((out["read"], out["changed"], out["rating"]), (3, 3, 1474))
        self.assertEqual(fake.calls[0][1], "Bearer tok")
        r = con.execute("SELECT local_date, themes, win FROM lichess_puzzle_activity ORDER BY id").fetchone()
        self.assertEqual((r["local_date"], json.loads(r["themes"]), r["win"]), ("2026-12-16", ["hangingPiece"], 1))
        self.assertEqual(con.execute("SELECT lichess_puzzle FROM rating_snapshots WHERE date='2026-12-16'").fetchone()[0], 1474)
        again = lichess.sync(con, lichess.Client("tok", opener=fake), daybook=None, today=WED)
        self.assertEqual(again["changed"], 0)
        self.assertIn(f"since={ms('2026-12-16 08:02') - 60_000}", fake.calls[-2][0])   # from the last one stored

    def test_refused_token_raises(self):
        with self.assertRaises(PermissionError):
            lichess.sync(db(), lichess.Client("bad", opener=FakeLichess([], status=401)), daybook=None)

    def test_token_from_env_file(self):
        from tests.helpers import tmpdir
        f = tmpdir() / ".env"
        f.write_text("OTHER=1\nLICHESS_TOKEN=lip_abc\n")
        with mock.patch.dict("os.environ", {"LICHESS_TOKEN": ""}):
            self.assertEqual(lichess.token(f), "lip_abc")


class ChecklistTest(unittest.TestCase):
    """GateTest's helpers, with Lichess connected."""
    TODAY = WED
    add = GateTest.add
    v = GateTest.v

    def setUp(self):
        self.con = db()
        p = mock.patch("domains.chess.today.connected", return_value=True)
        p.start()
        self.addCleanup(p.stop)

    def lichess(self, entries):
        lichess.sync(self.con, lichess.Client("t", opener=FakeLichess(entries)), daybook=None, today=WED)

    def items(self, d=WED):
        return {i["key"]: i for i in today.day(self.con, d, d)["items"]}

    def test_weekday_items_tick_from_the_data(self):
        it = self.items()
        self.assertEqual(list(it), ["lichess", "puzzles", "games", "lessons"])
        self.assertFalse(any(i["done"] for k, i in it.items() if k != "puzzles"))
        self.assertTrue(it["puzzles"]["done"])                       # no puzzles exist yet: nothing to do
        self.lichess(puzzles(15))
        self.add("g1", "2026-12-16 09:00", "loss")
        it = self.items()
        self.assertTrue(it["lichess"]["done"])
        self.assertIn("15 on the theme", it["lichess"]["detail"])
        self.assertTrue(it["games"]["done"])
        self.assertFalse(it["lessons"]["done"])
        self.assertEqual(it["lessons"]["missing"][0]["url"], "g1")
        gate.save_lesson(self.con, "g1", "Hung the knight on f6")
        self.assertTrue(today.day(self.con, WED, WED)["done"])

    def test_minutes_of_chess_today(self):
        self.lichess([entry("a", "2026-12-16 08:00"), entry("b", "2026-12-16 08:02")])
        self.add("g1", "2026-12-16 09:00", "win")                      # a 10-minute game
        m = today.minutes(self.con, WED)
        self.assertEqual((m["lichess"], m["games"], m["total"], m["plan"]), (3, 10, 13, 60))

    def test_minutes_cap_the_gaps(self):
        self.lichess([entry("a", "2026-12-16 08:00"), entry("b", "2026-12-16 08:02"), entry("c", "2026-12-16 12:00")])
        lz = today.lichess_day(self.con, "2026-12-16", "hangingPiece")
        self.assertEqual((lz["n"], lz["minutes"]), (3, 6))        # 1 + 2 + 3 (a 4-hour gap counts 3 min)

    def test_saturday_and_sunday(self):
        sat, sun = date(2026, 12, 19), date(2026, 12, 20)
        self.assertEqual(list(self.items(sat)), ["puzzles", "games", "lessons"])
        self.assertIn("2 games", self.items(sat)["games"]["label"])
        self.assertEqual(list(self.items(sun)), ["puzzles", "endgame", "week"])
        today.tick(self.con, "endgame", True, sun)
        today.tick(self.con, "week", True, sun)
        self.assertTrue(today.day(self.con, sun, sun)["done"])
        today.tick(self.con, "week", False, sun)
        self.assertFalse(today.day(self.con, sun, sun)["done"])
        with self.assertRaises(ValueError):
            today.tick(self.con, "games", True, sun)

    def test_streak(self):
        d1, d2 = date(2026, 12, 15), WED
        self.lichess(puzzles(15, "2026-12-15") + puzzles(15, "2026-12-16"))
        self.add("t1", "2026-12-15 09:00", "win")
        st = today.streak(self.con, d2)
        self.assertEqual((st["current"], st["best"]), (1, 1))             # today still open: yesterday counts
        self.add("w1", "2026-12-16 09:00", "win")
        st = today.streak(self.con, d2)
        self.assertEqual((st["current"], st["best"], st["missed"]), (2, 2, []))
        self.assertEqual(today.streak(self.con, date(2026, 12, 17))["current"], 2)
        self.assertEqual(today.streak(self.con, date(2026, 12, 18))["missed"], ["2026-12-17"])
        self.assertEqual(today.streak(self.con, d1 - (d2 - d1))["current"], 0)   # before the plan

    def test_own_puzzles_left_is_remembered(self):
        self.con.execute("INSERT INTO puzzles (url, ply, fen, created_at) VALUES ('u', 9, 'x', '2026-12-01T00:00:00Z')")
        self.con.commit()
        self.assertEqual(today.record(self.con, WED)["open"][:2], ["lichess", "puzzles"])
        self.assertEqual(self.con.execute("SELECT puzzles_left FROM daily_log WHERE date='2026-12-16'").fetchone()[0], 1)
        later = date(2026, 12, 17)
        self.assertFalse(self.items_on(WED, later)["puzzles"]["done"])   # judged by what was left that day

    def items_on(self, d, now):
        return {i["key"]: i for i in today.day(self.con, d, now)["items"]}

    def test_gate_puzzles_first_on_weekdays(self):
        self.assertEqual(self.v("training"), "train")
        self.lichess(puzzles(15))
        self.assertEqual(self.v("training"), "play")
        self.assertEqual(self.v("training", date(2026, 12, 19)), "play")     # Saturday: no tactics
        self.add("g", "2026-12-16 09:00", "win")
        self.assertEqual(self.v("training"), "stop")                          # budget still wins


if __name__ == "__main__":
    unittest.main()
