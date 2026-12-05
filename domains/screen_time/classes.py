"""
Productive / neutral / distracting — what each app's minutes count as.

Your pick (`screen_app_class`) wins; otherwise a built-in default for common apps; otherwise the app
is *unsorted* until you place it. Time the screenshots don't list (deleted apps) counts as distracting. Keys come from `screenshot.class_key`, so "Instagram" and
"instagram.com" are one thing. Each day's split is stored on `screen_time` (productive / neutral /
distracting / unsorted minutes) so trends, correlations and plan metrics read plain columns; picking
a class re-splits every day that app appears on.
"""

from __future__ import annotations

import sqlite3

CLASSES = ("productive", "neutral", "distracting")

BUILTIN: dict[str, str] = {}
for _k in ("instagram youtube tiktok x facebook reddit snapchat threads netflix primevideo disneyplus hbomax max "
           "twitch pinterest tinder bumble hinge 9gag bereal tumblr kick dazn movistarplus filmin skyshowtime "
           "candycrush clashroyale clashofclans pokemongo").split():
    BUILTIN[_k] = "distracting"
for _k in ("whatsapp messages phone facetime mail gmail telegram signal camera photos settings clock spotify "
           "music podcasts safari chrome weather wallet outlook teams slack linkedin discord messenger "
           "shazam appstore findmy contacts").split():
    BUILTIN[_k] = "neutral"
for _k in ("maps waze citymapper claude chatgpt notion calendar notes reminders garminconnect garmin strava "
           "duolingo kindle books anki revolut traderepublic ibkr ibkrmobile interactivebrokers n26 bbva "
           "caixabank imaginbank santander sabadell translate googletranslate files health fitness komoot "
           "flightradar24 windy zwift mywhoosh trainingpeaks intervalsicu github readwise wikipedia "
           "googledocs googlesheets docs sheets drive googledrive onedrive word excel powerpoint "
           "obsidian todoist things daybook coursera udemy khanacademy").split():
    BUILTIN[_k] = "productive"


def effective(stored: str | None, key: str) -> str | None:
    return stored if stored in CLASSES else BUILTIN.get(key)


def stored_classes(conn: sqlite3.Connection) -> dict[str, str]:
    return {r[0]: r[1] for r in conn.execute("SELECT class_key, class FROM screen_app_class")}


def class_of(conn: sqlite3.Connection, key: str, stored: dict[str, str] | None = None) -> str | None:
    stored = stored if stored is not None else stored_classes(conn)
    return effective(stored.get(key), key)


def resplit(conn: sqlite3.Connection, dates: list[str] | None = None) -> int:
    """Recompute the class minutes of these days (all days with app rows when None)."""
    if dates is None:
        dates = [r[0] for r in conn.execute("SELECT DISTINCT date FROM screen_app_usage")]
    stored = stored_classes(conn)
    for d in dates:
        row = conn.execute("SELECT total_minutes FROM screen_time WHERE date = ?", (d,)).fetchone()
        if not row:
            continue
        apps = conn.execute("SELECT class_key, bundle_id, app_name, minutes FROM screen_app_usage WHERE date = ?",
                            (d,)).fetchall()
        if not apps:
            conn.execute("""UPDATE screen_time SET productive_minutes = NULL, neutral_minutes = NULL,
                            distracting_minutes = NULL, unsorted_minutes = NULL WHERE date = ?""", (d,))
            continue
        split = {"productive": 0.0, "neutral": 0.0, "distracting": 0.0, None: 0.0}
        for key, bundle, name, minutes in apps:
            k = key or bundle
            split[effective(stored.get(k), k)] += minutes or 0
        listed = sum(split.values())
        total = row[0] or listed
        # Time the screenshots don't list is apps since deleted (Screen Time drops them) — the
        # Instagram you uninstalled to stop using. It counts as distracting.
        split["distracting"] += max(0.0, total - listed)
        conn.execute("""UPDATE screen_time SET productive_minutes = ?, neutral_minutes = ?,
                        distracting_minutes = ?, unsorted_minutes = ? WHERE date = ?""",
                     (round(split["productive"], 1), round(split["neutral"], 1),
                      round(split["distracting"], 1), round(split[None], 1), d))
    return len(dates)


def set_class(conn: sqlite3.Connection, key: str, cls: str | None) -> int:
    """Store (or clear, back to the default) one app's class and re-split its days."""
    if cls is None:
        conn.execute("DELETE FROM screen_app_class WHERE class_key = ?", (key,))
    else:
        if cls not in CLASSES:
            raise ValueError(f"class must be one of {CLASSES}")
        conn.execute("""INSERT INTO screen_app_class (class_key, class, updated_at)
                        VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%SZ','now'))
                        ON CONFLICT(class_key) DO UPDATE SET class = excluded.class,
                                                             updated_at = excluded.updated_at""", (key, cls))
    dates = [r[0] for r in conn.execute("SELECT DISTINCT date FROM screen_app_usage WHERE class_key = ?", (key,))]
    return resplit(conn, dates)
