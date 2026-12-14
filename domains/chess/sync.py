"""chess.com → chess.db: new games for every account, today's ratings, then the derived columns.

Hourly on the Pi (`step chess_fetch` in daily_sync.sh). A month is complete once it has been read
after it ended; until then it is asked again with its ETag (304 when nothing is new). Past months
are never re-read unless --full.

    python -m domains.chess.sync           # incremental
    python -m domains.chess.sync --full    # every month again (the Mac's backfill: make chess-backfill)
"""

from __future__ import annotations

import argparse
import sqlite3
from datetime import date, datetime, timezone

from domains.chess import derive
from domains.chess.db import connect, init
from domains.chess.sources.chesscom import Client, parse_game, parse_stats
from domains.chess.store import columns, upsert

SOURCE_EXCLUDE = {"local_date", "tz_source", "session_start", "session_pos", "gap_s", "loss_streak"}


def game_columns(con: sqlite3.Connection) -> list[str]:
    return [c for c in columns(con, "games") if c not in SOURCE_EXCLUDE]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _month_end(month: str) -> str:
    """'2026/12' → '2027-01-01T00:00:00Z' (the moment the month is over, UTC)."""
    y, m = map(int, month.split("/"))
    y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return f"{y:04d}-{m:02d}-01T00:00:00Z"


def sync_account(con: sqlite3.Connection, client: Client, user: str, full: bool = False) -> dict:
    archives = client.archives(user)
    known = {r["month"]: dict(r) for r in con.execute(
        "SELECT month, etag, fetched_at FROM fetched_months WHERE account=?", (user,))}
    cols = game_columns(con)
    read = changed = 0
    for url in archives:
        month = "/".join(url.rstrip("/").split("/")[-2:])
        k = known.get(month)
        complete = k is not None and (k["fetched_at"] or "") >= _month_end(month)
        if complete and not full:
            continue
        status, data, etag = client.get(url, None if full or k is None else k["etag"])
        fetched = _now()
        if status == 200 and data is not None:
            read += 1
            rows = [parse_game(g, user, fetched) for g in data.get("games", []) if g.get("url") and g.get("end_time")]
            # fetched_at changes every read: compare without it, so an unchanged game isn't "changed"
            changed += upsert(con, "games", ["url"], [c for c in cols if c != "fetched_at"], rows)
            con.executemany("UPDATE games SET fetched_at=? WHERE url=? AND fetched_at IS NULL",
                            [(fetched, r["url"]) for r in rows])
        if status in (200, 304):
            con.execute("INSERT INTO fetched_months (account, month, etag, fetched_at) VALUES (?,?,?,?) "
                        "ON CONFLICT(account, month) DO UPDATE SET etag=excluded.etag, fetched_at=excluded.fetched_at",
                        (user, month, etag, fetched))
        con.commit()
    total = con.execute("SELECT COUNT(*) FROM games WHERE account=?", (user,)).fetchone()[0]
    return {"account": user, "months": len(archives), "months_read": read, "changed": changed, "games": total}


def snapshot_ratings(con: sqlite3.Connection, client: Client, user: str, today: str | None = None) -> dict | None:
    stats = client.stats(user)
    if not stats:
        return None
    s = parse_stats(stats)
    upsert(con, "rating_snapshots", ["date"], ["date", "rapid", "blitz", "bullet", "daily", "rapid_best"],
           [{"date": today or date.today().isoformat(), **s}])
    con.commit()
    return s


def run(con: sqlite3.Connection, client: Client | None = None, full: bool = False, daybook=derive.DAYBOOK_PATH) -> dict:
    init(con)
    client = client or Client()
    users = [r["username"] for r in con.execute("SELECT username FROM accounts ORDER BY is_current DESC, username")]
    current = [r["username"] for r in con.execute("SELECT username FROM accounts WHERE is_current = 1")]
    out = {"accounts": [sync_account(con, client, u, full) for u in users]}
    out["ratings"] = {u: snapshot_ratings(con, client, u) for u in current}
    out["derived"] = derive.refresh(con, daybook)
    from domains.chess.gate import link_played
    out["linked"] = link_played(con)
    return out


def quick(con: sqlite3.Connection, client: Client | None = None, daybook=derive.DAYBOOK_PATH) -> dict:
    """The pre-game check's read: only the current account's open month (ETag), then derive."""
    init(con)
    client = client or Client(timeout=8, retries=2)
    user = con.execute("SELECT username FROM accounts WHERE is_current = 1").fetchone()[0]
    acc = sync_account(con, client, user)
    derive.refresh(con, daybook)
    from domains.chess.gate import link_played
    link_played(con)
    return acc


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--full", action="store_true", help="re-read every month")
    a = p.parse_args()
    con = connect()
    try:
        out = run(con, full=a.full)
    finally:
        con.close()
    for acc in out["accounts"]:
        print(f"{acc['account']}: {acc['months']} months, {acc['months_read']} read, "
              f"{acc['changed']} games new/changed, {acc['games']} stored")
    for u, r in out["ratings"].items():
        print(f"{u}: rapid {r and r['rapid']} (best {r and r['rapid_best']})")
    print(f"derived columns updated on {out['derived']} games")


if __name__ == "__main__":
    main()
