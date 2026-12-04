"""
Screen Time API.
GET  /screen-time/{date}         → daily summary + per-app breakdown, categories and class split
GET  /screen-time?start=&end=    → range of daily summaries
GET  /screen-time/report?days=   → Health → Screen: split per day, apps hurting most, weekly trend
GET  /screen-time/apps           → every app seen with its class
PUT  /screen-time/apps/{key}     → set (or clear) an app's class, re-splits its days
POST /screen-time/parse          → OCR words of screenshots (read on the phone) → draft, no AI
POST /screen-time/read           → screenshots → draft via Claude (fallback)
POST /screen-time/ingest         → save a day (screenshot draft, manual total, or iPhone Shortcuts)
"""


import json
import os
import sqlite3
from collections import defaultdict
from datetime import date as Date, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel

from domains.screen_time import classes as cls
from domains.screen_time.screenshot import class_key, draft, is_site, usage_id
from infrastructure.api.db import get_db

router = APIRouter(prefix="/screen-time", tags=["screen_time"])

DB = Annotated[sqlite3.Connection, Depends(get_db)]
Class = Literal["productive", "neutral", "distracting"]


class AppUsage(BaseModel):
    bundle_id: str
    app_name: str | None = None
    minutes: float
    kind: str | None = None
    key: str | None = None
    cls: Class | None = None        # effective class (your pick, else the default)


class CategoryUsage(BaseModel):
    name: str
    minutes: float


class Split(BaseModel):
    productive: float = 0
    neutral: float = 0
    distracting: float = 0
    unsorted: float = 0


class ScreenTimeSummary(BaseModel):
    date: str
    total_minutes: float | None = None
    unlocks: int | None = None
    notifications: int | None = None
    source: str | None = None
    top_app: str | None = None
    top_app_name: str | None = None
    top_app_minutes: float | None = None
    split: Split | None = None
    app_usage: list[AppUsage] = []
    categories: list[CategoryUsage] = []


def _split(row) -> Split | None:
    if row["productive_minutes"] is None:
        return None
    return Split(productive=row["productive_minutes"] or 0, neutral=row["neutral_minutes"] or 0,
                 distracting=row["distracting_minutes"] or 0, unsorted=row["unsorted_minutes"] or 0)


def _summary(conn: sqlite3.Connection, row, with_detail: bool) -> ScreenTimeSummary:
    out = ScreenTimeSummary(
        date=row["date"], total_minutes=row["total_minutes"], unlocks=row["unlocks"],
        notifications=row["notifications"], source=row["source"], top_app=row["top_app"],
        top_app_name=row["top_app_name"], top_app_minutes=row["top_app_minutes"], split=_split(row))
    if with_detail:
        stored = cls.stored_classes(conn)
        out.app_usage = [
            AppUsage(bundle_id=r["bundle_id"], app_name=r["app_name"], minutes=r["minutes"], kind=r["kind"],
                     key=r["class_key"], cls=cls.effective(stored.get(r["class_key"] or ""), r["class_key"] or ""))
            for r in conn.execute("SELECT * FROM screen_app_usage WHERE date = ? ORDER BY minutes DESC",
                                  (row["date"],))]
        out.categories = [CategoryUsage(name=r["category"], minutes=r["minutes"]) for r in conn.execute(
            "SELECT category, minutes FROM screen_category_usage WHERE date = ? ORDER BY minutes DESC",
            (row["date"],))]
    return out


# ── Report (Health → Screen) ──────────────────────────────────────────────────

def _avg(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 1) if xs else None


@router.get("/report")
def report(conn: DB, days: int = Query(30, ge=7, le=730), end: str | None = None):
    """The period's split per day, its averages against the period before, every app's minutes
    (with the previous period's average, so the ones growing stand out) and a weekly trend."""
    end_d = Date.fromisoformat(end) if end else Date.today()
    start_d = end_d - timedelta(days=days - 1)
    prev_start, prev_end = start_d - timedelta(days=days), start_d - timedelta(days=1)
    rows = conn.execute("SELECT * FROM screen_time WHERE date BETWEEN ? AND ? ORDER BY date",
                        (prev_start.isoformat(), end_d.isoformat())).fetchall()
    cur = [r for r in rows if r["date"] >= start_d.isoformat()]
    prev = [r for r in rows if r["date"] < start_d.isoformat()]

    def averages(rs) -> dict:
        split_rs = [r for r in rs if r["productive_minutes"] is not None]
        return {
            "days_logged": len(rs), "days_split": len(split_rs),
            "total": _avg([r["total_minutes"] for r in rs]),
            "pickups": _avg([r["unlocks"] for r in rs]),
            "productive": _avg([r["productive_minutes"] for r in split_rs]),
            "neutral": _avg([r["neutral_minutes"] for r in split_rs]),
            "distracting": _avg([r["distracting_minutes"] for r in split_rs]),
            "unsorted": _avg([r["unsorted_minutes"] for r in split_rs]),
        }

    avg_now, avg_prev = averages(cur), averages(prev)

    stored = cls.stored_classes(conn)
    apps: dict[str, dict] = {}
    for r in conn.execute(
            """SELECT date, class_key, bundle_id, app_name, kind, minutes FROM screen_app_usage
               WHERE date BETWEEN ? AND ? ORDER BY date""", (prev_start.isoformat(), end_d.isoformat())):
        key = r["class_key"] or r["bundle_id"]
        a = apps.setdefault(key, {"key": key, "name": None, "names": set(), "minutes": 0.0, "prev_minutes": 0.0,
                                  "days": set(), "last_date": None})
        if r["date"] >= start_d.isoformat():
            a["minutes"] += r["minutes"] or 0
            a["days"].add(r["date"])
        else:
            a["prev_minutes"] += r["minutes"] or 0
        a["names"].add(r["app_name"] or key)
        if r["kind"] != "site" or a["name"] is None:
            a["name"] = r["app_name"] or key
        a["last_date"] = r["date"]
    n_now, n_prev = max(1, avg_now["days_split"]), max(1, avg_prev["days_split"])
    app_list = []
    for a in apps.values():
        if a["minutes"] <= 0 and a["prev_minutes"] <= 0:
            continue
        app_list.append({
            "key": a["key"], "name": a["name"], "also": sorted(n for n in a["names"] if n != a["name"]),
            "cls": cls.effective(stored.get(a["key"]), a["key"]), "picked": a["key"] in stored,
            "minutes": round(a["minutes"], 1), "per_day": round(a["minutes"] / n_now, 1),
            "prev_per_day": round(a["prev_minutes"] / n_prev, 1) if avg_prev["days_split"] else None,
            "days_used": len(a["days"]), "last_date": a["last_date"],
        })
    app_list.sort(key=lambda a: -a["minutes"])

    weeks: dict[str, list] = defaultdict(list)
    for r in cur:
        d = Date.fromisoformat(r["date"])
        weeks[(d - timedelta(days=d.weekday())).isoformat()].append(r)
    week_list = [{"week": w, **averages(rs)} for w, rs in sorted(weeks.items())]

    cats: dict[str, float] = defaultdict(float)
    for r in conn.execute("SELECT category, minutes FROM screen_category_usage WHERE date BETWEEN ? AND ?",
                          (start_d.isoformat(), end_d.isoformat())):
        cats[r["category"]] += r["minutes"] or 0
    cat_days = conn.execute("SELECT COUNT(DISTINCT date) FROM screen_category_usage WHERE date BETWEEN ? AND ?",
                            (start_d.isoformat(), end_d.isoformat())).fetchone()[0] or 1

    return {
        "start": start_d.isoformat(), "end": end_d.isoformat(),
        "avg": avg_now, "prev": avg_prev,
        "days": [{"date": r["date"], "total": r["total_minutes"], "pickups": r["unlocks"],
                  "productive": r["productive_minutes"], "neutral": r["neutral_minutes"],
                  "distracting": r["distracting_minutes"], "unsorted": r["unsorted_minutes"]} for r in cur],
        "apps": app_list,
        "weeks": week_list,
        "categories": [{"name": c, "per_day": round(m / cat_days, 1)}
                       for c, m in sorted(cats.items(), key=lambda kv: -kv[1])],
    }


# ── App classes ───────────────────────────────────────────────────────────────

@router.get("/apps")
def list_apps(conn: DB):
    """Every app / site ever logged, with its class and how much of the last 30 days it took."""
    stored = cls.stored_classes(conn)
    since = (Date.today() - timedelta(days=29)).isoformat()
    out: dict[str, dict] = {}
    for r in conn.execute(
            """SELECT class_key, app_name, kind, MAX(date) AS last_date, COUNT(DISTINCT date) AS days,
                      SUM(CASE WHEN date >= ? THEN minutes ELSE 0 END) AS recent
               FROM screen_app_usage WHERE class_key IS NOT NULL
               GROUP BY class_key, app_name, kind""", (since,)):
        a = out.setdefault(r["class_key"], {"key": r["class_key"], "name": r["app_name"], "minutes_30d": 0.0,
                                            "days": 0, "last_date": r["last_date"]})
        if r["kind"] != "site":
            a["name"] = r["app_name"] or a["name"]
        a["minutes_30d"] = round(a["minutes_30d"] + (r["recent"] or 0), 1)
        a["days"] = max(a["days"], r["days"])
        a["last_date"] = max(a["last_date"], r["last_date"])
    for k, a in out.items():
        a["cls"] = cls.effective(stored.get(k), k)
        a["picked"] = k in stored
        a["default"] = cls.BUILTIN.get(k)
    return sorted(out.values(), key=lambda a: (-a["minutes_30d"], a["name"] or ""))


class ClassBody(BaseModel):
    cls: Class | None = None      # None → back to the default


@router.put("/apps/{key}")
def put_app_class(key: str, body: ClassBody, conn: DB):
    days = cls.set_class(conn, key, body.cls)
    conn.commit()
    return {"key": key, "cls": cls.effective(body.cls, key), "days_resplit": days}


# ── Screenshot → draft ────────────────────────────────────────────────────────

class OcrWord(BaseModel):
    text: str
    x0: float
    y0: float
    x1: float
    y1: float


class OcrPage(BaseModel):
    width: float = 0
    height: float = 0
    words: list[OcrWord] = []


class ParseBody(BaseModel):
    pages: list[OcrPage]
    today: str | None = None


def _with_classes(conn: sqlite3.Connection, d: dict) -> dict:
    stored = cls.stored_classes(conn)
    for a in d["apps"]:
        a["cls"] = cls.effective(stored.get(a["key"]), a["key"])
    existing = conn.execute("SELECT total_minutes, source FROM screen_time WHERE date = ?", (d["date"],)).fetchone()
    d["existing"] = dict(existing) if existing else None
    return d


_LAST_OCR = Path(__file__).parents[3] / "data" / "screen_time" / "last_ocr.json"


@router.post("/parse")
def parse(body: ParseBody, conn: DB):
    today = Date.fromisoformat(body.today) if body.today else Date.today()
    try:   # the last screenshots' OCR words, to replay a misread on the Mac (no image is kept)
        _LAST_OCR.parent.mkdir(parents=True, exist_ok=True)
        _LAST_OCR.write_text(json.dumps(body.model_dump()))
    except OSError:
        pass
    return _with_classes(conn, draft([p.model_dump() for p in body.pages], today))


@router.post("/read")
async def read_with_claude(conn: DB, files: list[UploadFile] = File(...), today: str | None = Form(None)):
    from domains.screen_time.vision import read_images
    images = [await f.read() for f in files][:4]
    d = read_images(images, Date.fromisoformat(today) if today else Date.today())
    if d is None:
        raise HTTPException(status_code=502, detail="Claude couldn't read the screenshots (is ANTHROPIC_API_KEY set on the Pi?)")
    return _with_classes(conn, d)


# ── Reads ─────────────────────────────────────────────────────────────────────

@router.get("/{date_str}", response_model=ScreenTimeSummary)
def get_screen_time(date_str: str, conn: DB):
    row = conn.execute("SELECT * FROM screen_time WHERE date = ?", (date_str,)).fetchone()
    if not row:
        return ScreenTimeSummary(date=date_str)
    return _summary(conn, row, with_detail=True)


@router.get("", response_model=list[ScreenTimeSummary])
def get_screen_time_range(conn: DB, start: str = Query(...), end: str = Query(...)):
    rows = conn.execute("SELECT * FROM screen_time WHERE date BETWEEN ? AND ? ORDER BY date",
                        (start, end)).fetchall()
    return [_summary(conn, r, with_detail=False) for r in rows]


# ── Ingest ────────────────────────────────────────────────────────────────────

class IngestAppUsage(BaseModel):
    bundle_id: str | None = None       # iPhone Shortcuts / Mac collector; screenshots send name only
    name: str | None = None
    minutes: float


class IngestPayload(BaseModel):
    date: str                          # YYYY-MM-DD
    total_minutes: float
    unlocks: int | None = None
    notifications: int | None = None
    source: str | None = None          # 'screenshot' | 'manual' | None (Shortcuts)
    categories: list[CategoryUsage] = []
    app_usage: list[IngestAppUsage] = []


def _token() -> str | None:
    token = os.environ.get("SCREEN_TIME_TOKEN")
    if token:
        return token
    from pathlib import Path
    env_file = Path(__file__).parents[3] / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.startswith("SCREEN_TIME_TOKEN="):
                return line.split("=", 1)[1].strip()
    return None


@router.post("/ingest")
def ingest_screen_time(request: Request, payload: IngestPayload, conn: DB):
    """
    Save one day. A manual total only changes the total (a screenshot's apps stay); anything else
    replaces the day. Optionally protected by Bearer token (set SCREEN_TIME_TOKEN in .env).
    """
    expected = _token()
    if expected:
        auth = request.headers.get("Authorization", "")
        token = auth.removeprefix("Bearer ").strip()
        if token != expected:
            raise HTTPException(status_code=401, detail="Invalid token")
    Date.fromisoformat(payload.date)

    if payload.source == "manual" and not payload.app_usage:
        cur = conn.execute("SELECT 1 FROM screen_time WHERE date = ?", (payload.date,)).fetchone()
        if cur:
            conn.execute("UPDATE screen_time SET total_minutes = ?, synced_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') "
                         "WHERE date = ?", (payload.total_minutes, payload.date))
            cls.resplit(conn, [payload.date])
            conn.commit()
            return {"status": "ok", "date": payload.date, "apps": None}

    apps = []
    for a in payload.app_usage:
        name = (a.name or "").strip() or (a.bundle_id or "").split(".")[-1]
        if not name or a.minutes is None or a.minutes < 0:
            continue
        apps.append({"id": a.bundle_id or usage_id(name), "name": name, "minutes": a.minutes,
                     "kind": "site" if is_site(name) else "app", "key": class_key(name)})
    merged: dict[str, dict] = {}
    for a in apps:                     # the same row typed twice → keep the larger
        if a["id"] not in merged or a["minutes"] > merged[a["id"]]["minutes"]:
            merged[a["id"]] = a
    apps = sorted(merged.values(), key=lambda a: -a["minutes"])
    top = apps[0] if apps else None

    conn.execute(
        """
        INSERT OR REPLACE INTO screen_time
            (date, total_minutes, unlocks, notifications, source, top_app, top_app_name, top_app_minutes,
             raw_payload, synced_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ','now'))
        """,
        (payload.date, payload.total_minutes, payload.unlocks, payload.notifications, payload.source,
         top["id"] if top else None, top["name"] if top else None, top["minutes"] if top else None,
         json.dumps(payload.model_dump())),
    )
    conn.execute("DELETE FROM screen_app_usage WHERE date = ?", (payload.date,))
    for a in apps:
        conn.execute("""INSERT INTO screen_app_usage (date, bundle_id, app_name, minutes, kind, class_key)
                        VALUES (?, ?, ?, ?, ?, ?)""",
                     (payload.date, a["id"], a["name"], a["minutes"], a["kind"], a["key"]))
    conn.execute("DELETE FROM screen_category_usage WHERE date = ?", (payload.date,))
    for c in payload.categories:
        if c.name and c.minutes > 0:
            conn.execute("INSERT OR REPLACE INTO screen_category_usage (date, category, minutes) VALUES (?, ?, ?)",
                         (payload.date, c.name, c.minutes))
    cls.resplit(conn, [payload.date])
    conn.commit()
    return {"status": "ok", "date": payload.date, "apps": len(apps)}
