"""Shows & films — the table, its one-time migrations and cover art.

A title is watched over `date_started`…`date_watched` (a film can take two evenings, a series weeks);
`date_watched` is the day you finished it (or the only day). Ratings are stars, 1–5 — the old 1–10
scores are halved once (`app_settings.shows_stars`). Covers need no key: a series from TVmaze, a film
from its English Wikipedia article's infobox poster (search "<title> film" — a Spanish/Catalan title
finds the article too), each falling back to the other. Fetched after a save and, for titles that never
had one, in the background on API startup.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request

COLUMNS = {
    "date_started": "TEXT",
    "cover_url": "TEXT",
    "cover_checked": "INTEGER NOT NULL DEFAULT 0",
}


def ensure(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shows (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            title        TEXT NOT NULL,
            date_watched TEXT,
            type         TEXT,
            genre        TEXT,
            platform     TEXT,
            companions   TEXT,
            rating_mf    INTEGER,
            rating_ad    INTEGER,
            notes        TEXT,
            created_at   TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at   TEXT NOT NULL DEFAULT (datetime('now'))
        )
    """)
    have = {r[1] for r in conn.execute("PRAGMA table_info(shows)")}
    for col, decl in COLUMNS.items():
        if col not in have:
            conn.execute(f"ALTER TABLE shows ADD COLUMN {col} {decl}")
    conn.execute("CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT)")
    done = conn.execute("SELECT 1 FROM app_settings WHERE key='shows_stars'").fetchone()
    if not done:
        for col in ("rating_mf", "rating_ad"):
            # 1–10 → 1–5 stars (9–10 → 5, 7–8 → 4, …); already-small values can't be told apart, so all are halved.
            conn.execute(f"UPDATE shows SET {col} = MAX(1, MIN(5, CAST(({col} + 1) / 2 AS INTEGER))) WHERE {col} IS NOT NULL")
        conn.execute("INSERT INTO app_settings (key, value) VALUES ('shows_stars', '1')")
    conn.commit()


UA = {"User-Agent": "Daybook/1.0 (personal journal; covers for logged films)"}


def _get(url: str, params: dict, timeout: int = 8) -> dict:
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def _tvmaze(title: str) -> str | None:
    try:
        d = _get("https://api.tvmaze.com/singlesearch/shows", {"q": title})
    except urllib.error.HTTPError as e:       # 404 = no such series
        if e.code == 404:
            return None
        raise
    img = d.get("image") or {}
    return img.get("original") or img.get("medium")


WIKI = "https://en.wikipedia.org/w/api.php"
_IMAGE = re.compile(r"^\s*\|\s*image\s*=\s*(.+?)\s*$", re.M)


def _infobox_image(wikitext: str) -> str | None:
    m = _IMAGE.search(wikitext)
    if not m:
        return None
    v = m.group(1)
    v = re.sub(r"^\[\[\s*(File|Image)\s*:", "", v, flags=re.I).split("|")[0].strip(" ]")
    v = re.sub(r"<!--.*?-->", "", v).strip()
    return v if re.search(r"\.(jpe?g|png|gif|webp)$", v, re.I) else None


def _wikipedia(title: str, kind: str | None) -> str | None:
    hint = "TV series" if kind == "show" else "documentary film" if kind == "documentary" else "film"
    found = _get(WIKI, {"action": "query", "list": "search", "srsearch": f"{title} {hint}", "srlimit": 3,
                        "format": "json", "formatversion": 2})
    for hit in found.get("query", {}).get("search", []):
        page = _get(WIKI, {"action": "query", "titles": hit["title"], "prop": "revisions", "rvprop": "content",
                           "rvslots": "main", "rvsection": 0, "format": "json", "formatversion": 2})
        try:
            text = page["query"]["pages"][0]["revisions"][0]["slots"]["main"]["content"]
        except (KeyError, IndexError):
            continue
        if "{{Infobox" not in text and "{{infobox" not in text:
            continue
        file = _infobox_image(text)
        if not file:
            continue
        info = _get(WIKI, {"action": "query", "titles": f"File:{file}", "prop": "imageinfo", "iiprop": "url",
                           "iiurlwidth": 500, "format": "json", "formatversion": 2})
        ii = (info.get("query", {}).get("pages", [{}])[0].get("imageinfo") or [{}])[0]
        url = ii.get("thumburl") or ii.get("url")
        if url:
            return url.split("?")[0]
    return None


class LookupFailed(Exception):
    """The sources couldn't be asked (offline, rate-limited) — try again later, unlike a plain miss."""


def fetch_cover_url(title: str, kind: str | None) -> str | None:
    """A poster for the title. A series: TVmaze, then Wikipedia. A film: Wikipedia only — TVmaze would
    answer any film title with some series. None = nothing found; LookupFailed = couldn't ask."""
    sources = [lambda: _tvmaze(title), lambda: _wikipedia(title, kind)] if kind == "show" else [lambda: _wikipedia(title, kind)]
    failed = False
    for src in sources:
        try:
            url = src()
            if url:
                return url
        except Exception:
            failed = True
        time.sleep(0.2)
    if failed:
        raise LookupFailed(title)
    return None


def fill_cover(conn: sqlite3.Connection, show_id: int) -> str | None:
    row = conn.execute("SELECT title, type FROM shows WHERE id=?", (show_id,)).fetchone()
    if not row:
        return None
    try:
        url = fetch_cover_url(row[0], row[1])
    except LookupFailed:
        return None                       # left unchecked: the next startup tries again
    conn.execute("UPDATE shows SET cover_url=COALESCE(?, cover_url), cover_checked=1 WHERE id=?", (url, show_id))
    conn.commit()
    return url


def backfill_covers(conn: sqlite3.Connection, limit: int = 200) -> int:
    """Titles that never had a cover looked up (once each — a miss isn't retried; Edit → refetch does)."""
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM shows WHERE cover_url IS NULL AND cover_checked = 0 ORDER BY id DESC LIMIT ?", (limit,))]
    for n, i in enumerate(ids):
        if n:
            time.sleep(1.0)               # gentle on Wikipedia / TVmaze (they rate-limit bursts)
        fill_cover(conn, i)
    return len(ids)
