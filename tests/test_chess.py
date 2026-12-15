"""Chess D1 + D1b: chess.com parsing, sync (ETag, month completeness), sessions, Mac → Pi import,
the pre-game check and the composure streak. No network: a fake chess.com answers."""

import json
import sqlite3
import unittest
from datetime import date, datetime, timezone

from domains.chess import derive, gate, summary, transfer
from domains.chess.db import connect, init
from domains.chess.sources import chesscom
from domains.chess.sync import run, sync_account
from tests.helpers import tmpdir


def pgn(start="2026.12.14 14:27:45", clocks=(595.7, 597.1, 591.7, 594.0, 580.0), tc="600"):
    d, t = start.split()
    moves = " ".join(f"{i // 2 + 1}{'.' if i % 2 == 0 else '...'} e4 {{[%clk 0:{int(c) // 60:02d}:{c % 60:04.1f}]}}"
                     for i, c in enumerate(clocks))
    return (f'[Event "Live Chess"]\n[UTCDate "{d}"]\n[UTCTime "{t}"]\n[TimeControl "{tc}"]\n'
            f'[StartTime "{t}"]\n[EndDate "{d}"]\n\n{moves} 1-0')


def game(url, end, me="win", opp="resigned", color="white", tc="600", tclass="rapid", start=None, rating=1000,
         rules="chess", rated=True, clocks=(595.7, 597.1, 591.7, 594.0, 580.0)):
    start = start or datetime.fromtimestamp(end - 600, timezone.utc).strftime("%Y.%m.%d %H:%M:%S")
    meside = {"username": "miqf", "rating": rating, "result": me}
    oppside = {"username": "rival", "rating": 1005, "result": opp}
    white, black = (meside, oppside) if color == "white" else (oppside, meside)
    return {"url": url, "end_time": end, "time_class": tclass, "time_control": tc, "rules": rules, "rated": rated,
            "white": white, "black": black, "eco": "https://www.chess.com/openings/Italian-Game-3...Bc5-4.c3",
            "pgn": pgn(start, clocks, tc)}


def ts(s):
    return int(datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp())


def db():
    con = connect(":memory:")
    init(con)
    return con


class FakeChessCom:
    """archives + months + stats; counts requests; answers 304 to a matching ETag."""

    def __init__(self, months, stats=None):
        self.months = months           # "YYYY/MM" → list of games
        self.stats = stats or {"chess_rapid": {"last": {"rating": 1002}, "best": {"rating": 1559}}}
        self.calls = []

    def __call__(self, url, headers):
        self.calls.append((url, headers.get("If-None-Match")))
        if url.endswith("/games/archives"):
            user = url.split("/player/")[1].split("/")[0]
            arch = [f"{chesscom.API}/{user}/games/{m}" for m in sorted(self.months)] if user == "miqf" else []
            return 200, json.dumps({"archives": arch}).encode(), {}
        if url.endswith("/stats"):
            return 200, json.dumps(self.stats).encode(), {}
        month = "/".join(url.split("/")[-2:])
        games = self.months.get(month, [])
        etag = f'"{month}-{len(games)}"'
        if headers.get("If-None-Match") == etag:
            return 304, b"", {}
        return 200, json.dumps({"games": games}).encode(), {"ETag": etag}


class ParseTest(unittest.TestCase):
    def test_pre_2020_ten_minute_labelled_blitz_is_kept_as_600(self):
        r = chesscom.parse_game(game("u1", ts("2019-03-01 10:10"), tclass="blitz"), "miqf")
        self.assertEqual((r["time_control"], r["time_class"]), ("600", "blitz"))

    def test_results(self):
        win = chesscom.parse_game(game("u", ts("2026-12-14 10:00"), me="win", opp="checkmated"), "miqf")
        self.assertEqual((win["result"], win["how"]), ("win", "checkmated"))
        draw = chesscom.parse_game(game("u", ts("2026-12-14 10:00"), me="repetition", opp="repetition"), "miqf")
        self.assertEqual((draw["result"], draw["how"]), ("draw", "repetition"))
        lost = chesscom.parse_game(game("u", ts("2026-12-14 10:00"), me="abandoned", opp="win"), "miqf")
        self.assertEqual((lost["result"], lost["how"]), ("loss", "abandoned"))

    def test_clocks_duration_colour_opening(self):
        r = chesscom.parse_game(game("u", ts("2026-12-14 14:46"), color="black", start="2026.12.14 14:27:45"), "miqf")
        self.assertEqual(r["my_color"], "black")
        self.assertEqual(r["my_clock_end"], 594.0)     # black's clocks are the odd ones
        self.assertEqual(r["opp_clock_end"], 580.0)
        self.assertEqual(r["n_moves"], 3)
        self.assertEqual(r["start_utc"], "2026-12-14T14:27:45Z")
        self.assertEqual(r["duration_s"], 18 * 60 + 15)
        self.assertEqual(r["opening"], "Italian Game")

    def test_increment_and_daily(self):
        inc = chesscom.parse_game(game("u", ts("2026-12-14 10:00"), tc="600+5"), "miqf")
        self.assertEqual(inc["time_control"], "600+5")
        daily = chesscom.parse_game(game("u", ts("2026-12-14 10:00"), tc="1/86400", tclass="daily",
                                         start="2026.12.10 09:00:00"), "miqf")
        self.assertIsNone(daily["duration_s"])

    def test_inconsistent_start_header_is_dropped(self):
        r = chesscom.parse_game(game("u", ts("2026-12-14 10:00"), start="2026.12.15 10:00:00"), "miqf")
        self.assertIsNone(r["start_utc"])
        self.assertIsNone(r["duration_s"])


class DeriveTest(unittest.TestCase):
    def test_local_date_uses_the_days_offset_else_madrid(self):
        # 23:30 UTC on 14 Dec: Madrid → 15 Dec; a day logged in Taipei (+480) → 15 Dec too; New York (−300) → 14 Dec
        self.assertEqual(derive.local_date("2026-12-14T23:30:00Z", {}), ("2026-12-15", "home"))
        self.assertEqual(derive.local_date("2026-12-14T20:00:00Z", {"2026-12-14": 480}), ("2026-12-15", "day"))
        self.assertEqual(derive.local_date("2026-12-15T02:00:00Z", {"2026-12-14": -300}), ("2026-12-14", "day"))

    def test_sessions_and_loss_streak(self):
        g = lambda u, start, res, dur=600: {"url": u, "start_utc": start, "duration_s": dur, "result": res}  # noqa
        s = derive.sessions([
            g("a", "2026-12-14T10:00:00Z", "loss"),
            g("b", "2026-12-14T10:12:00Z", "loss"),     # 2 min after a ended
            g("c", "2026-12-14T10:25:00Z", "win"),      # after 2 losses
            g("d", "2026-12-14T11:00:00Z", "loss"),     # 25 min gap → new session
            {"url": "x", "start_utc": None, "duration_s": None, "result": "win"},  # daily: left out
        ])
        self.assertEqual(s["a"], ("2026-12-14T10:00:00Z", 1, None, 0))
        self.assertEqual(s["b"][1:], (2, 120, 1))
        self.assertEqual(s["c"][1:], (3, 180, 2))
        self.assertEqual(s["d"], ("2026-12-14T11:00:00Z", 1, 1500, 0))
        self.assertNotIn("x", s)


class SyncTest(unittest.TestCase):
    def test_full_then_incremental_uses_etag_and_finishes_last_month(self):
        nov = [game("n1", ts("2026-11-30 20:00"))]
        fake = FakeChessCom({"2026/11": nov})
        con = db()
        client = chesscom.Client(opener=fake, sleep=lambda s: None)
        run(con, client, daybook=None)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM games").fetchone()[0], 1)
        con.execute("UPDATE fetched_months SET fetched_at='2026-11-30T21:00:00Z'")   # that read was on 30 Nov
        # a game lands late on 30 Nov after the read; December starts. November isn't complete yet → read again
        nov.append(game("n2", ts("2026-11-30 23:00")))
        fake.months["2026/12"] = [game("d1", ts("2026-12-01 10:00"))]
        fake.calls.clear()
        out = sync_account(con, client, "miqf")
        self.assertEqual(out["changed"], 2)
        # the same hour again: both months asked with their ETag → 304, nothing changes
        fake.calls.clear()
        out = sync_account(con, client, "miqf")
        self.assertEqual(out["changed"], 0)
        month_calls = [c for c in fake.calls if "/games/2026" in c[0]]
        self.assertTrue(all(etag for _, etag in month_calls))

    def test_complete_month_is_not_asked_again(self):
        fake = FakeChessCom({"2026/10": [game("o1", ts("2026-10-10 10:00"))]})
        con = db()
        client = chesscom.Client(opener=fake, sleep=lambda s: None)
        sync_account(con, client, "miqf")
        con.execute("UPDATE fetched_months SET fetched_at='2026-11-02T00:00:00Z'")
        fake.calls.clear()
        sync_account(con, client, "miqf")
        self.assertFalse([c for c in fake.calls if "/games/2026/10" in c[0]])

    def test_back_off_on_429(self):
        answers = [(429, b"", {}), (200, b'{"archives": []}', {})]
        slept = []
        c = chesscom.Client(opener=lambda u, h: answers.pop(0), sleep=slept.append)
        self.assertEqual(c.archives("miqf"), [])
        self.assertEqual(slept, [1])

    def test_ratings_snapshot(self):
        con = db()
        run(con, chesscom.Client(opener=FakeChessCom({}), sleep=lambda s: None), daybook=None)
        self.assertEqual(con.execute("SELECT rapid, rapid_best FROM rating_snapshots").fetchone()[:], (1002, 1559))


class TransferTest(unittest.TestCase):
    def setUp(self):
        self.mac, self.pi, self.dir = db(), db(), tmpdir()
        run(self.mac, chesscom.Client(opener=FakeChessCom({"2026/12": [
            game("g1", ts("2026-12-14 10:00")), game("g2", ts("2026-12-14 10:12"), me="checkmated", opp="win")]}),
            sleep=lambda s: None), daybook=None)

    def test_import_twice_changes_nothing(self):
        transfer.export(self.mac, self.dir)
        first = transfer.import_dir(self.pi, self.dir, daybook=None)
        self.assertEqual(first["games"], 2)
        again = transfer.import_dir(self.pi, self.dir, daybook=None)
        self.assertEqual(sum(again.values()), 0)
        self.assertEqual(self.pi.execute("SELECT COUNT(*) FROM games WHERE local_date IS NOT NULL").fetchone()[0], 2)

    def test_pi_only_tables_never_touched_or_accepted(self):
        self.pi.execute("INSERT INTO gate_checks (asked_at, local_date, verdict) VALUES ('x', '2026-12-14', 'play')")
        self.pi.execute("INSERT INTO puzzle_state (puzzle_id, box, due) VALUES (1, 3, '2026-12-20')")
        self.pi.commit()
        transfer.export(self.mac, self.dir)
        self.assertFalse(set(p.stem for p in self.dir.glob("*.jsonl")) & transfer.PI_ONLY)
        transfer.import_dir(self.pi, self.dir, daybook=None)
        self.assertEqual(self.pi.execute("SELECT box FROM puzzle_state").fetchone()[0], 3)
        self.assertEqual(self.pi.execute("SELECT COUNT(*) FROM gate_checks").fetchone()[0], 1)
        bad = tmpdir()
        (bad / "puzzle_state.jsonl").write_text(json.dumps({"_meta": {"format": 1, "table": "puzzle_state",
                                                                      "columns": ["puzzle_id", "box"]}}) + "\n")
        with self.assertRaises(transfer.ImportRefused):
            transfer.import_dir(self.pi, bad, daybook=None)

    def test_unknown_column_refuses_everything(self):
        transfer.export(self.mac, self.dir)
        p = self.dir / "accounts.jsonl"
        lines = p.read_text().splitlines()
        meta = json.loads(lines[0])
        meta["_meta"]["columns"].append("future_col")
        p.write_text("\n".join([json.dumps(meta)] + lines[1:]) + "\n")
        with self.assertRaises(transfer.ImportRefused):
            transfer.import_dir(self.pi, self.dir, daybook=None)
        self.assertEqual(self.pi.execute("SELECT COUNT(*) FROM games").fetchone()[0], 0)

    def test_game_fetched_by_the_pi_and_imported_from_the_mac_is_one_row(self):
        run(self.pi, chesscom.Client(opener=FakeChessCom({"2026/12": [game("g1", ts("2026-12-14 10:00"))]}),
                                     sleep=lambda s: None), daybook=None)
        transfer.export(self.mac, self.dir)
        changed = transfer.import_dir(self.pi, self.dir, daybook=None)
        self.assertEqual(changed["games"], 1)      # only g2 is new
        self.assertEqual(self.pi.execute("SELECT COUNT(*) FROM games").fetchone()[0], 2)


class GateTest(unittest.TestCase):
    TODAY = date(2026, 12, 16)   # a Wednesday: 1 game

    def setUp(self):
        self.con = db()
        from unittest import mock
        p = mock.patch("domains.chess.sources.lichess.token", return_value=None)   # Lichess not connected here
        p.start()
        self.addCleanup(p.stop)

    def add(self, url, start, result="win", tclass="rapid"):
        end = ts(start) + 600
        r = chesscom.parse_game(game(url, end, me="win" if result == "win" else "checkmated",
                                     opp="checkmated" if result == "win" else "win", tclass=tclass,
                                     start=datetime.fromtimestamp(ts(start), timezone.utc).strftime("%Y.%m.%d %H:%M:%S")),
                                "miqf")
        cols = list(r)
        self.con.execute(f"INSERT INTO games ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [r[c] for c in cols])
        derive.refresh(self.con, None)

    def v(self, reason=None, today=None):
        return gate.verdict(gate.state(self.con, today or self.TODAY), reason)[0]

    def test_play_needs_a_reason_then_plays(self):
        self.assertEqual(self.v(), "play")
        self.assertEqual(self.v("training"), "play")

    def test_bored_and_tilted_stop(self):
        self.assertEqual(self.v("bored"), "stop")
        self.assertEqual(self.v("tilted"), "stop")

    def test_budget_and_sunday(self):
        self.add("a", "2026-12-16 09:00")
        self.assertEqual(self.v("training"), "stop")
        self.assertEqual(self.v("training", date(2026, 12, 20)), "stop")   # Sunday

    def test_loss_needs_a_lesson_first(self):
        self.add("a", "2026-12-15 20:00", "loss")
        self.assertEqual(self.v("training"), "review")
        gate.save_lesson(self.con, "a", "Hung the knight after Qh4 — didn't look at her diagonal")
        self.assertEqual(self.v("training"), "play")

    def test_two_losses_in_a_row_stop_for_the_day(self):
        sat = date(2026, 12, 19)   # Saturday: 2 games allowed
        self.add("a", "2026-12-19 10:00", "loss")
        gate.save_lesson(self.con, "a", "x")
        self.add("b", "2026-12-19 10:12", "loss")
        gate.save_lesson(self.con, "b", "y")
        self.assertEqual(gate.verdict(gate.state(self.con, sat), "training")[0], "stop")

    def test_check_reuse_reason_pass_and_link(self):
        now = datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc)
        c = gate.open_check(self.con, self.TODAY, now)
        self.assertEqual(gate.open_check(self.con, self.TODAY, now)["id"], c["id"])   # reused
        self.assertFalse(gate.passes(self.con, now))
        gate.set_reason(self.con, c["id"], "training", self.TODAY)
        self.con.execute("UPDATE gate_checks SET asked_at=?", (now.strftime("%Y-%m-%dT%H:%M:%SZ"),))
        self.assertTrue(gate.passes(self.con, now))
        self.add("a", "2026-12-16 09:05")
        self.assertEqual(gate.link_played(self.con), 1)
        self.assertEqual(gate.out(self.con, c["id"])["played_url"], "a")


class ComposureTest(unittest.TestCase):
    def test_break_days_and_streak(self):
        con = db()
        for i, (u, start, res) in enumerate([("a", "2026-12-15 10:00", "loss"), ("b", "2026-12-15 10:12", "loss"),
                                             ("c", "2026-12-15 10:24", "win"), ("d", "2026-12-17 10:00", "win")]):
            r = chesscom.parse_game(game(u, ts(start) + 600, me="win" if res == "win" else "checkmated",
                                         opp="checkmated" if res == "win" else "win",
                                         start=datetime.fromtimestamp(ts(start), timezone.utc).strftime("%Y.%m.%d %H:%M:%S")),
                                    "miqf")
            con.execute(f"INSERT INTO games ({','.join(r)}) VALUES ({','.join('?' * len(r))})", list(r.values()))
        derive.refresh(con, None)
        self.assertEqual(summary.break_days(con), {"2026-12-15": "played on after 2 losses in a row"})
        c = summary.composure(con, date(2026, 12, 18), since="2026-12-15")
        self.assertEqual((c["current"], c["best"], c["last_break"]), (3, 3, "2026-12-15"))


if __name__ == "__main__":
    unittest.main()
