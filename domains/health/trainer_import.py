"""
Trainer-app rides (MyWhoosh, Zwift …) as activities of their own — without the watch.

A ride the watch also recorded is still one activity: the file merges into the watch's
(fit_import.attach, power + cadence onto its timeline). A ride the watch didn't record becomes
an `indoor_cycling` activity, source 'trainer', from the file alone: power, heart rate (a strap
paired to the app), cadence, speed, distance. Then the usual: metrics, load, the planned-session
link (also a session you already ticked as done), the training load from that day on.

Two ways in:
  · upload the .fit (the Log tab's "Add activity" sheet), and
  · pull from Intervals.icu — MyWhoosh uploads every ride there: `--pull` (hourly in daily_sync)
    takes the rides not from Garmin / Strava of the last 14 days and downloads their original file.

If the watch's copy turns up later (a late Garmin sync), `reconcile` merges the file into it and
the trainer activity steps aside (notes, links and the planned session move with it). The original
file is kept (trainer_imports.raw_gz) so that merge, or a re-import, always has it.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from domains.health.fit_file import parse_fit
from domains.health.fit_import import fit_series, merge_streams

SOURCE = "trainer"
TYPE = "indoor_cycling"
ICU = "https://intervals.icu/api/v1"
PULL_DAYS = 14
TIMEOUT = 30
# Intervals activity sources already in Daybook another way
SKIP_SOURCES = {"GARMIN_CONNECT", "GARMIN", "STRAVA"}
RIDE_TYPES = {"virtualride", "ride", "indoorcycling"}


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS trainer_imports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        origin TEXT NOT NULL,                 -- upload | intervals
        origin_id TEXT,                       -- the Intervals activity id
        activity_id TEXT,                     -- the activity it is (or was merged into)
        status TEXT NOT NULL,                 -- activity | merged | error
        filename TEXT, device TEXT, start_utc TEXT, error TEXT, raw_gz BLOB,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
        UNIQUE (origin, origin_id))""")


def activity_id_for(t0: float) -> str:
    return "trainer_" + datetime.fromtimestamp(t0, timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _unzip(data: bytes) -> bytes:
    return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data


def _name(filename: str | None, device: str | None) -> str:
    stem = (filename or "").rsplit("/", 1)[-1].rsplit(".", 1)[0].replace("_", " ").strip()
    if stem and not stem.replace("-", "").replace(" ", "").isdigit() and len(stem) <= 60:
        return stem
    return f"Indoor ride · {device}" if device and device.lower() != "garmin" else "Indoor ride"


def _record(conn, origin, origin_id, activity_id, status, filename, device, start_utc, raw, error=None):
    conn.execute("""INSERT INTO trainer_imports (origin, origin_id, activity_id, status, filename, device, start_utc,
                    error, raw_gz) VALUES (?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(origin, origin_id) DO UPDATE SET activity_id=excluded.activity_id,
                    status=excluded.status, error=excluded.error, raw_gz=COALESCE(excluded.raw_gz, raw_gz)""",
                 (origin, origin_id, activity_id, status, filename, device, start_utc, error,
                  gzip.compress(raw) if raw else None))


def import_fit(conn: sqlite3.Connection, data: bytes, filename: str | None = None, tz: str = "Europe/Madrid",
               origin: str = "upload", origin_id: str | None = None) -> dict:
    """{activity_id, status: created | merged | exists, date}. Raises ValueError on an unusable file."""
    from domains.coll.rides import find_twin
    ensure_table(conn)
    data = _unzip(data)
    parsed = parse_fit(data)
    recs = [r for r in parsed["records"] if r.get("ts")]
    if len(recs) < 60:
        raise ValueError("This file has under a minute of recording")
    fit = fit_series(recs)
    t0 = fit["t0"]
    n = max(len(v) for k, v in fit.items() if k != "t0")
    if n < 120:
        raise ValueError("Ride too short: under two minutes")
    start_utc = datetime.fromtimestamp(t0, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    start = datetime.fromtimestamp(t0, ZoneInfo(tz)).replace(tzinfo=None)
    day = start.date().isoformat()
    aid = activity_id_for(t0)
    oid = origin_id or start_utc

    # the watch recorded it too: one activity, the file's power merged into the watch's
    twin = find_twin(conn, start, n, tz, source="garmin")
    if twin:
        from domains.health import fit_import
        fit_import.attach(conn, twin, data, filename)
        _record(conn, origin, oid, twin, "merged", filename, parsed.get("device"), start_utc, data)
        conn.commit()
        return {"activity_id": twin, "status": "merged", "date": day}
    if conn.execute("SELECT 1 FROM activities WHERE id=?", (aid,)).fetchone():
        _record(conn, origin, oid, aid, "activity", filename, parsed.get("device"), start_utc, data)
        conn.commit()
        return {"activity_id": aid, "status": "exists", "date": day}

    timeline = {"sumduration": list(range(n)), "directtimestamp": [int((t0 + s) * 1000) for s in range(n)]}
    streams, summ = merge_streams(timeline, fit, 0)
    hr = [v for v in streams.get("directheartrate") or [] if v]
    moving = summ["moving_s"] or n
    dist = summ["distance_m"]
    kj = sum(p or 0 for p in streams.get("directpower") or []) / 1000
    conn.execute("INSERT OR IGNORE INTO days (date) VALUES (?)", (day,))
    conn.execute(
        """INSERT INTO activities
           (id, date, source, activity_type, name, start_time, duration_seconds, moving_time_seconds,
            distance_meters, elevation_gain_meters, avg_heart_rate, max_heart_rate, avg_speed_mps,
            avg_power_watts, calories, raw_payload, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, strftime('%Y-%m-%dT%H:%M:%SZ','now'))""",
        (aid, day, SOURCE, TYPE, _name(filename, parsed.get("device")), start.strftime("%Y-%m-%d %H:%M:%S"), n,
         moving, dist, None, round(sum(hr) / len(hr)) if hr else None, round(max(hr)) if hr else None,
         round(dist / moving, 3) if dist and moving else None, summ["avg_power_w"],
         round(kj) if kj else None,                       # ~1 kcal per kJ of work at the pedals
         json.dumps({"source": SOURCE, "origin": origin, "origin_id": origin_id, "device": parsed.get("device"),
                     "filename": filename, "indoor": True})))
    conn.executemany("INSERT INTO activity_streams (activity_id, stream_type, data_json) VALUES (?,?,?)",
                     [(aid, k, json.dumps(v)) for k, v in streams.items()])
    _record(conn, origin, oid, aid, "activity", filename, parsed.get("device"), start_utc, data)
    conn.commit()
    return {"activity_id": aid, "status": "created", "date": day}


def finish(conn, result: dict, log=print) -> None:
    """Metrics, analysis, the planned-session link and the training load — as for a Coll ride."""
    from domains.coll.rides import finish as ride_finish
    ride_finish(conn, result["activity_id"], result["date"], log=log)


# ── the watch's copy turns up later ─────────────────────────────────────────

def reconcile(conn: sqlite3.Connection, tz: str, days: int = 21) -> list[tuple[str, str]]:
    from domains.coll.rides import _naive_local, absorb, find_twin
    from domains.health import fit_import
    try:
        ensure_table(conn)
        rows = conn.execute("SELECT id, start_time, duration_seconds FROM activities WHERE source=? AND date >= ?",
                            (SOURCE, (date.today() - timedelta(days=days)).isoformat())).fetchall()
    except sqlite3.OperationalError:
        return []
    done = []
    for r in rows:
        s = _naive_local(r["start_time"], tz)          # ours: local time
        twin = find_twin(conn, s, r["duration_seconds"] or 0, tz) if s else None
        if not twin:
            continue
        imp = conn.execute("SELECT id, raw_gz, filename FROM trainer_imports WHERE activity_id=? AND raw_gz IS NOT NULL "
                           "ORDER BY id DESC LIMIT 1", (r["id"],)).fetchone()
        # re-pointed first: absorb clears every row still naming the trainer activity
        conn.execute("UPDATE trainer_imports SET activity_id=?, status='merged' WHERE activity_id=?", (twin, r["id"]))
        absorb(conn, r["id"], twin)
        if imp:
            try:
                fit_import.attach(conn, twin, gzip.decompress(imp["raw_gz"]), imp["filename"])
            except Exception:                                     # noqa: BLE001 — the watch's copy stands
                pass
        done.append((r["id"], twin))
    if done:
        conn.commit()
    return done


def merge_duplicates(conn, tz: str, log=print) -> list[tuple[str, str]]:
    """reconcile + finish the watch's activity (load, plan link) — the hourly pull runs it, so a ride the
    watch synced after the import never stays twice."""
    out = reconcile(conn, tz)
    for tid, garmin_id in out:
        log(f"trainer ride {tid} → merged into {garmin_id}")
        row = conn.execute("SELECT date FROM activities WHERE id=?", (garmin_id,)).fetchone()
        if row:
            finish(conn, {"activity_id": garmin_id, "date": row["date"]}, log=log)
    return out


# ── Intervals.icu ───────────────────────────────────────────────────────────

class Client:
    def __init__(self, api_key: str):
        import requests
        self.s = requests.Session()
        self.s.auth = ("API_KEY", api_key)

    def activities(self, oldest: str, newest: str) -> list[dict]:
        r = self.s.get(f"{ICU}/athlete/0/activities", params={"oldest": oldest, "newest": newest}, timeout=TIMEOUT)
        if r.status_code >= 400:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
        return r.json() or []

    def file(self, icu_id: str) -> bytes:
        """The ride's original file; Intervals' own FIT when the original can't be had."""
        last = None
        for path in ("file", "fit-file"):
            r = self.s.get(f"{ICU}/activity/{icu_id}/{path}", timeout=TIMEOUT)
            if r.status_code < 400 and r.content:
                return r.content
            last = f"HTTP {r.status_code}: {r.text[:120]}"
        raise RuntimeError(last or "no file")


def wanted(a: dict) -> bool:
    src = str(a.get("source") or "").upper()
    typ = str(a.get("type") or "").lower().replace("_", "")
    return src not in SKIP_SOURCES and typ in RIDE_TYPES and bool(a.get("id"))


def pull(conn: sqlite3.Connection, client, tz: str, days: int = PULL_DAYS, today: date | None = None,
         log=print) -> list[dict]:
    """New trainer rides from Intervals.icu → activities. Each ride is tried once a run; a failed
    download is kept with its error and tried again next time."""
    ensure_table(conn)
    today = today or date.today()
    acts = client.activities((today - timedelta(days=days)).isoformat(), today.isoformat())
    out = []
    for a in acts:
        if not wanted(a):
            continue
        oid = str(a["id"])
        seen = conn.execute("SELECT status FROM trainer_imports WHERE origin='intervals' AND origin_id=?",
                            (oid,)).fetchone()
        if seen and seen["status"] != "error":
            continue
        try:
            data = client.file(oid)
            res = import_fit(conn, data, a.get("name") or None, tz, origin="intervals", origin_id=oid)
            out.append(res)
            log(f"intervals {oid} ({a.get('name')}): {res['status']} → {res['activity_id']}")
        except Exception as e:                                   # noqa: BLE001
            _record(conn, "intervals", oid, None, "error", a.get("name"), a.get("device_name"),
                    a.get("start_date"), None, str(e)[:300])
            conn.commit()
            log(f"intervals {oid}: {e}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--pull", action="store_true", help="import new trainer rides from Intervals.icu")
    ap.add_argument("--days", type=int, default=PULL_DAYS)
    ap.add_argument("file", nargs="?", help="a .fit file to import")
    args = ap.parse_args()
    from infrastructure.db.connection import get_connection
    from infrastructure.db.usertime import current_tz
    conn = get_connection()
    tz = current_tz()
    if args.file:
        with open(args.file, "rb") as f:
            res = import_fit(conn, f.read(), os.path.basename(args.file), tz)
        finish(conn, res)
        print(res)
    elif args.pull:
        merge_duplicates(conn, tz)
        key = os.getenv("INTERVALS_API_KEY", "").strip()
        if not key:
            print("INTERVALS_API_KEY not set — nothing to pull", file=sys.stderr)
            return
        for res in pull(conn, Client(key), tz, args.days, log=lambda m: print(m, file=sys.stderr)):
            if res["status"] in ("created", "merged"):
                finish(conn, res, log=lambda m: print(m, file=sys.stderr))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
