"""Lichess (D6): my puzzle activity and puzzle rating, with a personal token (scope puzzle:read).

The token lives in the Pi's .env as LICHESS_TOKEN (never synced, never in the repo). Without one this
does nothing and says so — the checklist then shows Lichess as "not connected".

  GET /api/puzzle/activity?since=<ms>   ndjson, newest first: {date, win, puzzle: {id, rating, themes, …}}
  GET /api/account                      perfs.puzzle.rating → rating_snapshots.lichess_puzzle

Each puzzle round is stored once by puzzle id (Lichess keeps one round per puzzle and player), with
its local day worked out like a game's (that day's Daybook timezone, else Madrid).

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
from domains.chess.sources.chesscom import _ssl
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


def _get(url: str, headers: dict, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl()) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b""


def _ms(iso: str) -> int:
    return int(datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() * 1000)


def parse(entry: dict, offsets: dict[str, int]) -> dict:
    when = datetime.fromtimestamp(entry["date"] / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pz = entry.get("puzzle") or {}
    themes = pz.get("themes") or []
    return {"id": pz["id"], "date": when, "local_date": derive.local_date(when, offsets)[0],
            "theme": themes[0] if themes else None, "themes": json.dumps(themes),
            "puzzle_rating": pz.get("rating"), "win": int(bool(entry.get("win")))}


def sync(con: sqlite3.Connection, client: Client, daybook=derive.DAYBOOK_PATH, today: date | None = None) -> dict:
    init(con)
    last = con.execute("SELECT MAX(date) FROM lichess_puzzle_activity").fetchone()[0]
    since = _ms(last) - 60_000 if last else _ms(f"{FIRST_SINCE}T00:00:00Z")
    offsets = derive.day_offsets(daybook)
    rows = [parse(e, offsets) for e in client.activity(since) if (e.get("puzzle") or {}).get("id")]
    cols = ["id", "date", "local_date", "theme", "themes", "puzzle_rating", "win"]
    changed = upsert(con, "lichess_puzzle_activity", ["id"], cols, rows) if rows else 0
    rating = None
    try:
        rating = ((client.account().get("perfs") or {}).get("puzzle") or {}).get("rating")
    except (RuntimeError, PermissionError, ValueError):
        pass
    if rating:
        upsert(con, "rating_snapshots", ["date"], ["date", "lichess_puzzle"],
               [{"date": (today or date.today()).isoformat(), "lichess_puzzle": rating}])
    con.commit()
    return {"read": len(rows), "changed": changed, "rating": rating}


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
    return sync(con, Client(tok, timeout=6))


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
