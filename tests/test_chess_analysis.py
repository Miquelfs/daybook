"""Chess D2 + D3: per-move analysis (stub engine — no Stockfish needed), rule flags, explanations,
puzzle acceptance, the spaced-repetition schedule, the prototype progress move, the engine watchdog."""

import json
import unittest
from datetime import date

try:
    import chess
    HAVE_CHESS = True
except ImportError:          # the Pi before `pip install -r requirements.txt`
    HAVE_CHESS = False

from domains.chess.db import connect, init
from tests.helpers import tmpdir

ITALIAN = "1. e4 e5 2. Nf3 Nc6 3. d4 exd4 4. Nxd4 Nxd4 5. Qxd4 Qe7 6. Bd3 Nf6 7. O-O d6 8. Re1 Qd7 9. Bf4 Be7 10. Nc3 Qg4 11. h3"


def pgn_with_clocks(moves: str, clocks: list[float]) -> str:
    toks, out, k = moves.split(), [], 0
    for t in toks:
        if t[0].isdigit():
            out.append(t)
            continue
        c = clocks[k] if k < len(clocks) else 500
        out.append(f"{t} {{[%clk 0:{int(c) // 60:02d}:{c % 60:04.1f}]}}")
        k += 1
    return '[Event "Live Chess"]\n[Result "*"]\n\n' + " ".join(out) + " *"


def stub(cp_by_ply: dict[int, int]):
    """evaluate(board): cp from the side to move's view by ply (default 0); pv = first legal move."""
    def ev(board):
        moves = list(board.legal_moves)
        if not moves:
            return []
        return [{"move": moves[0], "cp": cp_by_ply.get(len(board.move_stack), 0), "mate": None, "pv": [moves[0]]}]
    return ev


@unittest.skipUnless(HAVE_CHESS, "python-chess not installed")
class AnalysisTest(unittest.TestCase):
    def test_win_chance_labels(self):
        from domains.chess.analysis.games import label, wc
        self.assertEqual(label(0.30), "blunder")
        self.assertEqual(label(0.2999), "mistake")
        self.assertEqual(label(0.10), "inaccuracy")
        self.assertEqual(label(0.0999), "ok")
        self.assertAlmostEqual(wc(0), 0.0)
        self.assertGreater(wc(300), 0.5)

    def test_phase(self):
        from domains.chess.analysis.games import phase
        self.assertEqual(phase(chess.Board(), 12), "opening")
        self.assertEqual(phase(chess.Board(), 13), "middlegame")
        self.assertEqual(phase(chess.Board("4k3/8/8/8/8/8/8/R3K2R w - - 0 30"), 30), "endgame")

    def test_blunder_punish_and_flags(self):
        from domains.chess.analysis.games import analyse_game
        # I'm white. Key k = the position after k moves, cp from the side to move's view.
        # 2.Nf3: +40 → −400 for me (black +400 to move): a blunder.
        # 2…Nc6 hands it back: +350 for me — their blunder; 3.Bc4 keeps +350 (black −350): punished.
        cps = {0: 30, 1: -30, 2: 40, 3: 400, 4: 350, 5: -350, 6: 0}
        clocks = [598, 598, 597, 597, 596, 596, 595]   # 2.Nf3 took 1 s → a fast blunder
        game = {"url": "g", "pgn": pgn_with_clocks("1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5", clocks),
                "my_color": "white", "time_control": "600", "result": "loss", "my_clock_end": 400}
        rows, m = analyse_game(stub(cps), game, "metrics·t·100k")
        by_ply = {r["ply"]: r for r in rows}
        self.assertEqual(sorted(by_ply), [1, 3, 5, 7])
        self.assertEqual(by_ply[3]["label"], "blunder")
        self.assertEqual(by_ply[3]["think_time"], 1.0)
        self.assertEqual(m["fast_blunders"], 1)
        self.assertEqual(by_ply[5]["opp_blundered"], 1)        # black's 2…Nc6 handed back the game
        self.assertEqual(by_ply[5]["punished"], 1)
        self.assertEqual((m["opp_blunders"], m["punished"]), (1, 1))
        self.assertEqual(m["decisive_blunder_ply"], 3)
        flags = json.loads(m["rule_flags"])
        self.assertEqual(flags["lost_with_time"], 400)
        self.assertIn("fast_blunders", flags)

    def test_skipped_position_carries_the_last_eval(self):
        from domains.chess.analysis.games import analyse_game

        def ev(board):
            if len(board.move_stack) == 3:
                return []        # the engine gave up on this one
            return stub({})(board)
        game = {"url": "g", "pgn": pgn_with_clocks("1. e4 e5 2. Nf3 Nc6", []), "my_color": "white",
                "time_control": "600", "result": "win", "my_clock_end": 500}
        rows, m = analyse_game(ev, game, "k")
        self.assertEqual(m["blunders"], 0)

    def test_opening_habits(self):
        from domains.chess.analysis.games import opening_habits
        import chess.pgn, io
        g = chess.pgn.read_game(io.StringIO("1. f3 e5 2. g4 Qh4# *"))
        self.assertEqual(opening_habits(list(g.mainline()), g.board(), chess.WHITE), ["pawn_f3", "pawn_g4"])
        g = chess.pgn.read_game(io.StringIO("1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# *"))
        self.assertEqual(opening_habits(list(g.mainline()), g.board(), chess.WHITE), ["early_queen"])
        moves = "1. a3 a6 2. a4 a5 3. b3 b6 4. b4 b5 5. c3 c6 6. c4 c5 7. d3 d6 8. h3 h6 9. h4 h5 10. Nh3 Nh6"
        g = chess.pgn.read_game(io.StringIO(moves + " *"))
        self.assertIn("not_castled", opening_habits(list(g.mainline()), g.board(), chess.BLACK))

    def test_explain_h3_ignores_the_threat_to_the_bishop(self):
        """Prototype case: 11.h3 leaves the bishop on f4 to the queen on g4."""
        from domains.chess.analysis import explain
        import chess.pgn, io
        g = chess.pgn.read_game(io.StringIO(ITALIAN + " *"))
        b = g.board()
        moves = list(g.mainline_moves())
        for m in moves[:-1]:
            b.push(m)
        facts = explain.why(b.fen(), moves[-1].uci(), ["g4f4"], is_best=False)
        text = " ".join(f["t"] for f in facts)
        self.assertIn("ignores the threat to your bishop on f4", text)
        self.assertTrue(any(s["brush"] == "red" for f in facts for s in f["shapes"]))


@unittest.skipUnless(HAVE_CHESS, "python-chess not installed")
class PuzzleJudgeTest(unittest.TestCase):
    def test_one_winning_move(self):
        from domains.chess.puzzles.build import judge
        scored = [{"uci": "a", "cp": 400}, {"uci": "b", "cp": 0}, {"uci": "c", "cp": -50}]
        keep, reason, f = judge(scored, "b", 0)
        self.assertTrue(keep)
        self.assertEqual(f["accepted"], ["a"])

    def test_many_equal_moves_rejected(self):
        from domains.chess.puzzles.build import judge
        scored = [{"uci": u, "cp": 100} for u in "abcde"] + [{"uci": "z", "cp": -400}]
        self.assertEqual(judge(scored, "z", 0)[1], "no clear answer")

    def test_everything_loses_rejected(self):
        from domains.chess.puzzles.build import judge
        scored = [{"uci": "a", "cp": -400}, {"uci": "b", "cp": -900}]
        self.assertEqual(judge(scored, "b", 0)[1], "lost anyway")

    def test_game_move_was_fine_rejected(self):
        from domains.chess.puzzles.build import judge
        scored = [{"uci": "a", "cp": 200}, {"uci": "b", "cp": 190}, {"uci": "c", "cp": -300}]
        self.assertEqual(judge(scored, "b", 0)[1], "game move was fine")


def puzzle_db(n=12):
    con = connect(":memory:")
    init(con)
    for i in range(n):
        con.execute("""INSERT INTO puzzles (url, ply, move_no, fen, my_color, played_san, played_uci, accepted,
                       solution, refutation, kind, themes, phase, game_date) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (f"g{i}", 9, 5, chess.Board().fen() if HAVE_CHESS else "x", "white", "a3", "a2a3", '["e2e4"]',
                     '["e2e4", "e7e5"]', "e5", "hung_material" if i % 2 else "other",
                     '["hangingPiece"]' if i == 11 else "[]", "opening", f"2026-12-{i + 1:02d}"))
    con.commit()
    return con


@unittest.skipUnless(HAVE_CHESS, "python-chess not installed")
class ScheduleTest(unittest.TestCase):
    D = date(2026, 12, 16)

    def test_box_transitions(self):
        from domains.chess.puzzles import schedule as s
        con = puzzle_db()
        self.assertEqual(s.answer(con, 1, True, today=self.D)["box"], 1)          # new + correct → box 1, 3 days
        self.assertEqual(s.answer(con, 1, True, today=self.D)["due"], "2026-12-23")
        self.assertEqual(s.answer(con, 1, True, hint=True, today=self.D)["box"], 2)   # hint keeps the box
        r = s.answer(con, 1, False, answer_uci="a2a3", today=self.D)
        self.assertEqual((r["box"], r["due"], r["lapses"], r["repeated_game_move"]), (0, "2026-12-17", 1, True))

    def test_leech_gets_flagged(self):
        from domains.chess.puzzles import schedule as s
        con = puzzle_db()
        for _ in range(4):
            r = s.answer(con, 2, False, today=self.D)
        self.assertTrue(r["leech"])
        self.assertEqual(len(s.pending_flags(con)), 1)

    def test_queue_new_cap_and_order(self):
        from domains.chess.puzzles import schedule as s
        con = puzzle_db()
        q = s.queue(con, self.D, theme="hangingPiece")
        self.assertEqual(len(q), s.NEW_PER_DAY)
        self.assertEqual(q[0]["url"], "g11")                   # theme of the week first
        self.assertEqual(q[1]["kind"], "hung_material")        # then hung material, newest first
        self.assertIn("why", q[0])
        # 3 seen today → 7 new left; seen ones aren't due until tomorrow
        for pid in (1, 2, 3):
            s.answer(con, pid, False, today=self.D)
        self.assertEqual(len(s.queue(con, self.D)), s.NEW_PER_DAY - 3)
        self.assertEqual(len([p for p in s.queue(con, date(2026, 12, 17)) if p["box"] == 0]), 3)

    def test_daily_max_and_a_finished_day_stays_finished(self):
        from datetime import timedelta
        from domains.chess.puzzles import schedule as s
        con = puzzle_db(40)
        old = date(2026, 12, 1)
        for pid in range(1, 26):                                 # 25 puzzles wrong long ago → all due today
            s.answer(con, pid, False, today=old)
        q = s.queue(con, self.D)
        self.assertEqual(len(q), s.DAILY_MAX)                    # due first, capped; no room for new
        self.assertTrue(all(p["box"] == 0 for p in q))
        self.assertEqual(s.left_today(con, self.D), s.DAILY_MAX)
        for p in q:
            s.answer(con, p["id"], True, today=self.D)
        self.assertEqual(s.queue(con, self.D), [])               # done: asking again gives nothing
        self.assertEqual(s.left_today(con, self.D), 0)
        st = s.stats(con, self.D)
        self.assertEqual((st["due"], st["due_all"], st["left_today"]), (0, 5, 0))   # 5 wait for tomorrow
        self.assertEqual(len(s.queue(con, self.D + timedelta(days=1))), 5 + s.NEW_PER_DAY)

    def test_flag_and_explanation_round_trip(self):
        from domains.chess.puzzles import schedule as s
        con = puzzle_db()
        s.flag(con, 3, "why not Bf4?")
        self.assertEqual(s.pending_flags(con)[0]["question"], "why not Bf4?")
        s.explain_flag(con, 3, "Because the queen on g4 takes it.")
        self.assertEqual(s.pending_flags(con), [])
        self.assertEqual(s.one(con, 3)["flag"]["explanation"], "Because the queen on g4 takes it.")


@unittest.skipUnless(HAVE_CHESS, "python-chess not installed")
class PrototypeProgressTest(unittest.TestCase):
    def test_moves_once_and_never_over_daybook_progress(self):
        import sqlite3
        from domains.chess.puzzles import prototype, schedule
        d = tmpdir()
        proto = sqlite3.connect(d / "proto.db")
        proto.executescript("""CREATE TABLE puzzles (id INTEGER PRIMARY KEY, url, ply);
            CREATE TABLE puzzle_state (puzzle_id, box, due);
            CREATE TABLE puzzle_reviews (puzzle_id, reviewed_at, correct, answer, seconds);
            CREATE TABLE puzzle_flags (puzzle_id, flagged_at, question, explanation, explained_at);
            INSERT INTO puzzles VALUES (7, 'g1', 9), (8, 'g2', 9), (9, 'gone', 3);
            INSERT INTO puzzle_state VALUES (7, 2, '2026-12-20'), (8, 0, '2026-12-15'), (9, 1, '2026-12-15');
            INSERT INTO puzzle_reviews VALUES (7, '2026-12-14T10:00:00', 1, 'e2e4', 4.0), (8, '2026-12-14T10:01:00', 0, 'a2a3', 9.0);""")
        proto.commit()
        prototype.export(str(d / "proto.db"), str(d / "p.json"))
        con = puzzle_db()
        schedule.answer(con, 2, True, today=date(2026, 12, 16))     # g1 already practised in Daybook
        out = prototype.import_progress(con, str(d / "p.json"))
        self.assertEqual((out["matched"], out["missing"], out["states"]), (2, 1, 1))
        self.assertEqual(con.execute("SELECT box FROM puzzle_state WHERE puzzle_id=2").fetchone()[0], 1)   # untouched
        self.assertEqual(con.execute("SELECT box, lapses FROM puzzle_state WHERE puzzle_id=3").fetchone()[:], (0, 1))
        again = prototype.import_progress(con, str(d / "p.json"))
        self.assertEqual((again["states"], again["reviews"]), (0, 0))


class TransferPuzzleTest(unittest.TestCase):
    def test_retired_on_the_pi_survives_an_import(self):
        from domains.chess import transfer
        mac, pi, d = connect(":memory:"), connect(":memory:"), tmpdir()
        init(mac)
        init(pi)
        row = ("g1", 9, "fen", '["e2e4"]', '["e2e4"]', "own")
        for c in (mac, pi):
            c.execute("INSERT INTO puzzles (url, ply, fen, accepted, solution, source) VALUES (?,?,?,?,?,?)", row)
            c.commit()
        pi.execute("UPDATE puzzles SET retired = 1")
        pi.commit()
        transfer.export(mac, d)
        changed = transfer.import_dir(pi, d, daybook=None)
        self.assertEqual(changed["puzzles"], 0)
        self.assertEqual(pi.execute("SELECT retired FROM puzzles").fetchone()[0], 1)


@unittest.skipUnless(HAVE_CHESS, "python-chess not installed")
@unittest.skipUnless(HAVE_CHESS, "python-chess not installed")
class ReviewTest(unittest.TestCase):
    """The review page's data: curve over every position, key moments, the single-game filter, job status."""

    def setUp(self):
        from domains.chess.analysis.games import analyse_game
        from domains.chess.analysis.run import store
        self.con = connect(":memory:")
        init(self.con)
        cps = {0: 30, 1: -30, 2: 40, 3: 400, 4: 350, 5: -350, 6: 0}
        clocks = [598, 598, 597, 597, 596, 596, 595]
        self.url = "https://www.chess.com/game/live/42"
        pg = pgn_with_clocks("1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5", clocks)
        self.con.execute("""INSERT INTO games (url, account, end_time, pgn, my_color, result, time_control, time_class,
                            rules, rated, n_moves, local_date) VALUES (?, 'miqf', 1, ?, 'white', 'loss', '600', 'rapid',
                            'chess', 1, 4, '2026-12-15')""", (self.url, pg))
        self.game = {"url": self.url, "pgn": pg, "my_color": "white", "time_control": "600", "result": "loss",
                     "my_clock_end": 400}
        rows, m = analyse_game(stub(cps), self.game, "metrics·t·100k")
        self.pending_before = __import__("domains.chess.analysis.run", fromlist=["pending"]).pending(self.con, url=self.url)
        store(self.con, rows, m)

    def test_review_curve_and_moments(self):
        from domains.chess import review
        r = review.review(self.con, "42")
        self.assertTrue(r["analysed"])
        self.assertEqual([p["ply"] for p in r["curve"]], list(range(0, 8)))      # every position up to my last move
        self.assertEqual(r["curve"][0]["score"], review.score(30))
        kinds = [(m["ply"], m["kind"]) for m in r["moments"]]
        self.assertIn((3, "blunder"), kinds)
        self.assertIn((5, "punished"), kinds)
        self.assertIsNone(review.review(self.con, "nope"))

    def test_single_game_pending_ignores_time_control(self):
        from domains.chess.analysis.run import pending
        self.assertEqual(len(self.pending_before), 1)
        self.assertEqual(pending(self.con, url=self.url), [])                  # analysed now

    def test_job_status(self):
        import os
        import time
        from unittest import mock
        from domains.chess.analysis import job
        d = tmpdir()
        with mock.patch.dict(os.environ, {"CHESS_DB": str(d / "chess.db")}):
            self.assertIsNone(job.read_status(self.url))
            job._write(self.url, {"state": "running", "pid": None, "asked": time.time()})
            self.assertEqual(job.read_status(self.url)["state"], "running")          # just asked: still starting
            job._write(self.url, {"state": "running", "pid": None, "asked": time.time() - 60})
            self.assertEqual(job.read_status(self.url)["state"], "failed")
            job._write(self.url, {"state": "running", "pid": os.getpid()})
            self.assertEqual(job.read_status(self.url)["state"], "running")          # alive
            job._write(self.url, {"state": "running", "pid": 2 ** 22 + 12345})
            self.assertEqual(job.read_status(self.url)["state"], "failed")           # gone


class EngineWatchdogTest(unittest.TestCase):
    def test_silent_engine_is_restarted_then_skipped(self):
        from domains.chess.analysis import engine as E

        class Silent:
            def analyse(self, *a, **k):
                raise TimeoutError

            def close(self):
                pass

        eng = E.Engine.__new__(E.Engine)
        eng.profile, eng.restarts, eng.skipped, eng.path = E.METRICS, 0, 0, "x"
        eng.sf = Silent()
        eng._start = lambda: setattr(eng, "sf", Silent())
        self.assertEqual(eng.analyse(chess.Board(), E.METRICS), [])
        self.assertEqual((eng.restarts, eng.skipped), (2, 1))


if __name__ == "__main__":
    unittest.main()
