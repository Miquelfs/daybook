"""Lichess games → lichess_games → the engine queue and puzzle candidates, never `games` (chess.com is the plan)."""

import json
import unittest

from domains.chess.db import connect, init
from domains.chess.sources import lichess

PGN = """[Event "Rated rapid game"]
[Site "https://lichess.org/abcd1234"]
[White "miqf"]
[Black "rival"]

1. e4 { [%clk 0:10:00] } e5 { [%clk 0:10:00] } 2. Nf3 { [%clk 0:09:55] } Nc6 { [%clk 0:09:50] } 3. Bc4 { [%clk 0:09:40] } 1-0
"""


def game(gid="abcd1234", variant="standard", winner="white", me_white=True, last_ms=1_766_000_000_000):
    me = {"user": {"name": "miqf"}, "rating": 1650}
    opp = {"user": {"name": "rival"}, "rating": 1700}
    return {"id": gid, "rated": True, "variant": variant, "speed": "rapid", "createdAt": last_ms - 900_000,
            "lastMoveAt": last_ms, "status": "resign", "winner": winner,
            "players": {"white": me if me_white else opp, "black": opp if me_white else me},
            "opening": {"name": "Italian Game"}, "moves": "e4 e5 Nf3 Nc6 Bc4",
            "clock": {"initial": 600, "increment": 0}, "pgn": PGN}


class FakeLichess:
    def __init__(self, games):
        self.games, self.urls = games, []

    def __call__(self, url, headers):
        self.urls.append(url)
        if "/games/user/" in url:
            return 200, "\n".join(json.dumps(g) for g in self.games).encode()
        if "/puzzle/activity" in url:
            return 200, b""
        return 200, json.dumps({"username": "miqf", "perfs": {"puzzle": {"rating": 1500}}}).encode()


def db():
    con = connect(":memory:")
    init(con)
    return con


class LichessGamesTest(unittest.TestCase):
    def test_parse(self):
        r = lichess.parse_game(game(), "miqf", {})
        self.assertEqual(r["url"], "https://lichess.org/abcd1234")
        self.assertEqual((r["my_color"], r["result"], r["time_control"], r["n_moves"]), ("white", "win", "600", 3))
        self.assertEqual(r["my_clock_end"], 580)
        self.assertEqual(lichess.parse_game(game(winner="white", me_white=False), "miqf", {})["result"], "loss")
        self.assertEqual(lichess.parse_game(game(winner=None), "miqf", {})["result"], "draw")
        self.assertIsNone(lichess.parse_game(game(variant="chess960"), "miqf", {}))

    def test_sync_fills_lichess_games_not_games(self):
        con = db()
        fake = FakeLichess([game(), game("efgh5678")])
        out = lichess.sync(con, lichess.Client("t", opener=fake), daybook=None)
        self.assertEqual(out["games"]["games"], 2)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM lichess_games").fetchone()[0], 2)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM games").fetchone()[0], 0)
        url = next(u for u in fake.urls if "/games/user/miqf" in u)
        self.assertIn("perfType=rapid,classical", url)
        again = lichess.sync(con, lichess.Client("t", opener=fake), daybook=None)
        self.assertEqual(again["games"]["changed"], 0)

    def test_the_quick_pull_reads_no_games(self):
        con = db()
        fake = FakeLichess([game()])
        lichess.sync(con, lichess.Client("t", opener=fake), daybook=None, with_games=False)
        self.assertFalse(any("/games/user/" in u for u in fake.urls))

    def test_engine_queue_and_puzzle_candidates_include_lichess(self):
        from domains.chess.analysis.run import pending
        from domains.chess.puzzles.build import candidates
        con = db()
        row = lichess.parse_game(game(), "miqf", {})
        row["local_date"] = "2026-12-17"
        con.execute(f"INSERT INTO lichess_games ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
        self.assertEqual([g["url"] for g in pending(con, since="2026-12-01")], [row["url"]])
        con.execute("INSERT INTO game_metrics (url, run_key) VALUES (?, 'metrics·t')", (row["url"],))
        con.execute("""INSERT INTO moves (url, ply, run_key, move_no, fen, played_uci, cp_before, cp_after, label)
                       VALUES (?, 5, 'metrics·t', 3, 'x', 'f1c4', 50, -300, 'blunder')""", (row["url"],))
        self.assertEqual(pending(con, since="2026-12-01"), [])
        c = candidates(con, since="2026-12-01")
        self.assertEqual([(x["url"], x["ply"], x["my_color"]) for x in c], [(row["url"], 5, "white")])

    def test_listed_and_reviewed_next_to_chesscom(self):
        from domains.chess import review, summary
        con = db()
        for gid, ms in (("abcd1234", 1_766_000_000_000), ("efgh5678", 1_766_200_000_000)):
            row = lichess.parse_game(game(gid, last_ms=ms), "miqf", {})
            con.execute(f"INSERT INTO lichess_games ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                        list(row.values()))
        con.execute("""INSERT INTO games (url, account, end_time, time_class, time_control, my_color, result, pgn, n_moves)
                       VALUES ('https://www.chess.com/game/live/111', 'miqf', 1766100000, 'rapid', '600', 'black',
                               'loss', ?, 3)""", (PGN,))
        mixed = summary.recent_games(con, 12, lichess=True)
        self.assertEqual([(g["id"], g["site"]) for g in mixed],
                         [("efgh5678", "lichess"), ("111", "chesscom"), ("abcd1234", "lichess")])
        self.assertEqual(mixed[0]["time_class"], "rapid")
        self.assertEqual([g["id"] for g in summary.recent_games(con, 1, offset=1, lichess=True)], ["111"])
        self.assertEqual([g["id"] for g in summary.recent_games(con, 12)], ["111"])      # chess.com only by default
        r = review.review(con, "abcd1234")
        self.assertEqual((r["game"]["site"], r["game"]["time_class"], r["game"]["session_pos"]), ("lichess", "rapid", None))
        self.assertEqual((r["prev"], r["next"]), (None, "efgh5678"))                      # neighbours on Lichess only
        self.assertEqual(review.review(con, "111")["game"]["site"], "chesscom")
        self.assertIsNone(review.review(con, "nope"))


if __name__ == "__main__":
    unittest.main()
