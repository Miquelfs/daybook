"""Lichess (D6): my puzzle activity and puzzle rating, with a personal token (scope puzzle:read).

The token lives in the Pi's .env as LICHESS_TOKEN (never synced, never in the repo). Without one this
does nothing and says so — the checklist then shows Lichess as "not connected".

  GET /api/puzzle/activity?since=<ms>   ndjson, newest first: {date, win, puzzle: {id, rating, themes, …}}
  GET /api/account                      perfs.puzzle.rating → rating_snapshots.lichess_puzzle

Each puzzle round is stored once by puzzle id (Lichess keeps one round per puzzle and player), with
its local day worked out like a game's (that day's Daybook timezone, else Madrid).

My Lichess **games** (rapid + classical, standard) go to `lichess_games` — only so the engine and the
puzzle builder make puzzles from them too. They never touch `games`: chess.com is the plan.

  GET /api/games/user/<me>?since=<ms>&perfType=rapid,classical&clocks=true&opening=true&pgnInJson=true

  python -m domains.chess.sources.lichess          hourly `step chess_lichess`
"""

from __future__ import annotations

import json
import os
import sqlite3
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from domains.chess import derive
from domains.chess.db import connect, init
from domains.chess.sources.chesscom import _ssl, clocks
from domains.chess.store import upsert

API = "https://lichess.org/api"
UA = "daybook-chess/1.0 (personal training log)"
FIRST_SINCE = "2026-11-15"      # the first sync reads back to here (a month before the plan)


def token(env_file: Path | None = None) -> str | None:
    t = os.environ.get("LICHESS_TOKEN")
    if t:
        return t.strip()
    env_file = env_file or Path(__file__).resolve().parents[3] / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.startswith("LICHESS_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"\'') or None
    return None


class Client:
    """`opener(url, headers) -> (status, body)` is swappable for the tests."""

    def __init__(self, tok: str, opener=None, timeout: float = 20):
        self.headers = {"User-Agent": UA, "Authorization": f"Bearer {tok}"}
        self.open = opener or (lambda url, headers: _get(url, headers, timeout))

    def _get(self, path: str, accept: str = "application/json") -> bytes:
        status, body = self.open(f"{API}{path}", {**self.headers, "Accept": accept})
        if status == 401:
            raise PermissionError("Lichess refused the token (expired, or missing the puzzle:read scope)")
        if status >= 400:
            raise RuntimeError(f"Lichess answered {status}: {path}")
        return body

    def activity(self, since_ms: int) -> list[dict]:
        body = self._get(f"/puzzle/activity?since={since_ms}", "application/x-ndjson")
        return [json.loads(line) for line in body.decode().splitlines() if line.strip()]

    def account(self) -> dict:
        return json.loads(self._get("/account"))

    def games(self, user: str, since_ms: int) -> list[dict]:
        q = (f"/games/user/{user}?since={since_ms}&perfType={','.join(GAME_SPEEDS)}"
             f"&clocks=true&opening=true&pgnInJson=true")
        body = self._get(q, "application/x-ndjson")
        return [json.loads(line) for line in body.decode().splitlines() if line.strip()]


def _get(url: str, headers: dict, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl()) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b""


def _ms(iso: str) -> int:
    return int(datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() * 1000)


GAME_SPEEDS = ("rapid", "classical")   # closest to 10|0; blitz habits aren't the ones to train
GAME_COLS = ["url", "account", "end_time", "start_utc", "speed", "time_control", "rated", "my_color", "my_rating",
             "opp_rating", "opp_name", "result", "how", "opening", "n_moves", "my_clock_end", "pgn", "local_date",
             "fetched_at"]


def _iso_ms(ms: int | None) -> str | None:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ms else None


def parse_game(g: dict, user: str, offsets: dict[str, int], fetched_at: str | None = None) -> dict | None:
    """One game from the export (ndjson) → a lichess_games row, or None when it isn't one to analyse."""
    if (g.get("variant") or "standard") != "standard" or not g.get("pgn") or not g.get("id"):
        return None
    players = g.get("players") or {}
    white = ((players.get("white") or {}).get("user") or {}).get("name") or ""
    me_white = white.lower() == user.lower()
    me, opp = (players.get("white"), players.get("black")) if me_white else (players.get("black"), players.get("white"))
    me, opp = me or {}, opp or {}
    color = "white" if me_white else "black"
    winner = g.get("winner")
    result = "draw" if not winner else ("win" if winner == color else "loss")
    clk = clocks(g["pgn"])
    mine = clk[0::2] if me_white else clk[1::2]
    clock = g.get("clock") or {}
    tc = None
    if clock.get("initial") is not None:
        tc = str(clock["initial"]) + (f"+{clock['increment']}" if clock.get("increment") else "")
    end = _iso_ms(g.get("lastMoveAt") or g.get("createdAt"))
    return {
        "url": f"https://lichess.org/{g['id']}",
        "account": user,
        "end_time": int((g.get("lastMoveAt") or g.get("createdAt")) / 1000),
        "start_utc": _iso_ms(g.get("createdAt")),
        "speed": g.get("speed"),
        "time_control": tc,
        "rated": int(bool(g.get("rated"))),
        "my_color": color,
        "my_rating": me.get("rating"),
        "opp_rating": opp.get("rating"),
        "opp_name": ((opp.get("user") or {}).get("name")) or ("Stockfish" if opp.get("aiLevel") else None),
        "result": result,
        "how": g.get("status"),
        "opening": (g.get("opening") or {}).get("name"),
        "n_moves": (len((g.get("moves") or "").split()) + 1) // 2,
        "my_clock_end": mine[-1] if mine else None,
        "pgn": g["pgn"],
        "local_date": derive.local_date(end, offsets)[0] if end else None,
        "fetched_at": fetched_at,
    }


def sync_games(con: sqlite3.Connection, client: Client, user: str, daybook=derive.DAYBOOK_PATH) -> dict:
    """New games since the last one read (a minute's overlap; upsert makes a re-read free)."""
    last = con.execute("SELECT MAX(end_time) FROM lichess_games WHERE account=?", (user,)).fetchone()[0]
    since = (last - 60) * 1000 if last else _ms(f"{FIRST_SINCE}T00:00:00Z")
    offsets = derive.day_offsets(daybook)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [r for r in (parse_game(g, user, offsets, now) for g in client.games(user, since)) if r]
    changed = upsert(con, "lichess_games", ["url"], GAME_COLS, rows) if rows else 0
    con.commit()
    return {"games": len(rows), "changed": changed}


def parse(entry: dict, offsets: dict[str, int]) -> dict:
    when = datetime.fromtimestamp(entry["date"] / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pz = entry.get("puzzle") or {}
    themes = pz.get("themes") or []
    return {"id": pz["id"], "date": when, "local_date": derive.local_date(when, offsets)[0],
            "theme": themes[0] if themes else None, "themes": json.dumps(themes),
            "puzzle_rating": pz.get("rating"), "win": int(bool(entry.get("win")))}


def sync(con: sqlite3.Connection, client: Client, daybook=derive.DAYBOOK_PATH, today: date | None = None,
         with_games: bool = True) -> dict:
    init(con)
    last = con.execute("SELECT MAX(date) FROM lichess_puzzle_activity").fetchone()[0]
    since = _ms(last) - 60_000 if last else _ms(f"{FIRST_SINCE}T00:00:00Z")
    offsets = derive.day_offsets(daybook)
    rows = [parse(e, offsets) for e in client.activity(since) if (e.get("puzzle") or {}).get("id")]
    cols = ["id", "date", "local_date", "theme", "themes", "puzzle_rating", "win"]
    changed = upsert(con, "lichess_puzzle_activity", ["id"], cols, rows) if rows else 0
    rating, user = None, None
    try:
        acc = client.account()
        rating = ((acc.get("perfs") or {}).get("puzzle") or {}).get("rating")
        user = acc.get("username")
    except (RuntimeError, PermissionError, ValueError):
        pass
    if rating:
        upsert(con, "rating_snapshots", ["date"], ["date", "lichess_puzzle"],
               [{"date": (today or date.today()).isoformat(), "lichess_puzzle": rating}])
    con.commit()
    out = {"read": len(rows), "changed": changed, "rating": rating}
    if user and with_games:
        try:
            out["games"] = sync_games(con, client, user, daybook)
        except (RuntimeError, PermissionError, ValueError, OSError) as e:
            out["games"] = f"not read: {e}"
    return out


def last_read(con: sqlite3.Connection) -> str | None:
    return con.execute("SELECT MAX(date) FROM lichess_puzzle_activity").fetchone()[0]


_last_quick: dict[str, datetime] = {}


def quick(con: sqlite3.Connection, min_gap_s: int = 90) -> dict | None:
    """For the checklist and the pre-game check: a pull right now, at most every `min_gap_s`."""
    tok = token()
    if not tok:
        return None
    now = datetime.now(timezone.utc)
    if (t := _last_quick.get("at")) and now - t < timedelta(seconds=min_gap_s):
        return None
    _last_quick["at"] = now
    return sync(con, Client(tok, timeout=6), with_games=False)


def main() -> None:
    tok = token()
    con = connect()
    try:
        init(con)
        if not tok:
            print("lichess: no LICHESS_TOKEN in .env — skipped")
        else:
            print(f"lichess: {sync(con, Client(tok))}")
        from domains.chess.today import record
        print(f"chess checklist today: {record(con)}")
    finally:
        con.close()


if __name__ == "__main__":
    main()
