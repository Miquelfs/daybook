"""
Daybook FastAPI backend.
Local only — binds to 0.0.0.0:8000 behind Tailscale. Never expose publicly.
"""

import os
import subprocess
import sys
from pathlib import Path

from fastapi import FastAPI, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel
from fastapi.staticfiles import StaticFiles

from infrastructure.api.routers import days, insights, questionnaire
from infrastructure.api.routers import locations
from infrastructure.api.routers import money
from infrastructure.api.routers import groceries as groceries_module
from infrastructure.api.routers import budget as budget_module
from infrastructure.api.routers import contacts
from infrastructure.api.routers import activities
from infrastructure.api.routers import health
from infrastructure.api.routers import wrapped as wrapped_module
from infrastructure.api.routers import gear as gear_module
from infrastructure.api.routers import training
from infrastructure.api.routers import stats
from infrastructure.api.routers import tags as tags_module
from infrastructure.api.routers import correlations as correlations_module
from infrastructure.api.routers import weather as weather_module
from infrastructure.api.routers import screen_time as screen_time_module
from infrastructure.api.routers import books as books_module
from infrastructure.api.routers import songs as songs_module
from infrastructure.api.routers import passenger_flights as passenger_flights_module
from infrastructure.api.routers import life as life_module
from infrastructure.api.routers import aviation as aviation_module
from infrastructure.api.routers import restaurants as restaurants_module
from infrastructure.api.routers import shows as shows_module
from infrastructure.api.routers import decisions as decisions_module
from infrastructure.api.routers import roster as roster_module
from infrastructure.api.routers import experiments as experiments_module
from infrastructure.api.routers import injuries as injuries_module
from infrastructure.api.routers import ai as ai_module
from infrastructure.api.routers import race_plans as race_plans_module
from infrastructure.api.routers import nutrition as nutrition_module
from infrastructure.api.routers import food as food_module
from infrastructure.api.routers import wellness as wellness_module
from infrastructure.api.routers import system as system_module
from infrastructure.api.routers import plans as plans_module
from infrastructure.api.routers import coll as coll_module
from infrastructure.api.routers import ask as ask_module
from infrastructure.api.routers import travel as travel_module
from infrastructure.api.routers import statements as statements_module
from infrastructure.api.routers import vehicles as vehicles_module
from infrastructure.api.routers import chess as chess_module

VERSION = "0.1.0"
ROOT = Path(__file__).parents[2]

# Load .env from repo root so CORS_ORIGINS, TZ, etc. are available
# without having to prefix every `nohup` command with env vars.
_env_file = ROOT / ".env"
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

_docs_url = None if os.getenv("DISABLE_DOCS") else "/docs"

app = FastAPI(
    title="Daybook API",
    version=VERSION,
    docs_url=_docs_url,
    redoc_url=None,
)

_cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
# The web app on the tailnet, by name or by address: http://daybook-pi:3000, its MagicDNS
# full name (daybook-pi.<tailnet>.ts.net) or a Tailscale IP (100.x) — CORS_ORIGINS adds others.
_cors_regex = os.getenv("CORS_ORIGIN_REGEX",
                        r"https?://(daybook-pi(\.[a-z0-9-]+\.ts\.net)?|100\.\d{1,3}\.\d{1,3}\.\d{1,3})(:\d+)?$")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _cors_origins],
    allow_origin_regex=_cors_regex or None,
    allow_methods=["GET", "PATCH", "POST", "DELETE"],
    allow_headers=["*"],
)
# Big JSON (route maps, road coverage) over Tailscale to the phone: compress it.
app.add_middleware(GZipMiddleware, minimum_size=2048)

# ── Your timezone, process-wide ──────────────────────────────────────────────
# Every date.today()/datetime.now() in the API follows where you are (set by
# the phone/browser via /settings/timezone), re-read at most every 30 s.
import time as _time
from infrastructure.db import usertime as _usertime

_tz_checked = {"at": 0.0}
_usertime.apply_tz(_usertime.read_tz())


@app.middleware("http")
async def _user_timezone(request, call_next):
    if _time.time() - _tz_checked["at"] > 30:
        _usertime.apply_tz(_usertime.read_tz())
        _tz_checked["at"] = _time.time()
    return await call_next(request)


class TimezoneIn(BaseModel):
    timezone: str


@app.get("/settings/timezone")
def get_timezone():
    return {"timezone": _usertime.current_tz(), "home": _usertime.HOME_TZ}


@app.post("/settings/timezone")
def set_timezone(body: TimezoneIn):
    from fastapi import HTTPException as _HTTPException
    try:
        tz = _usertime.write_tz(body.timezone)
    except ValueError as e:
        raise _HTTPException(status_code=422, detail=str(e))
    _tz_checked["at"] = _time.time()
    return {"timezone": tz}


app.include_router(days.router)
app.include_router(system_module.router)
app.include_router(chess_module.router)
app.include_router(insights.router)
app.include_router(questionnaire.router)
app.include_router(locations.router)
app.include_router(money.router)
app.include_router(groceries_module.router)
app.include_router(budget_module.router)
app.include_router(contacts.router)
app.include_router(activities.router)
app.include_router(health.router)
app.include_router(wrapped_module.router)
app.include_router(gear_module.router)
app.include_router(training.router)
app.include_router(stats.router)
app.include_router(tags_module.tags_router)
app.include_router(tags_module.day_tags_router)
app.include_router(correlations_module.router)
app.include_router(weather_module.router)
app.include_router(screen_time_module.router)
app.include_router(books_module.router)
app.include_router(songs_module.router)
app.include_router(passenger_flights_module.router)
app.include_router(life_module.router)
app.include_router(aviation_module.router)
app.include_router(restaurants_module.router)
app.include_router(shows_module.router)
app.include_router(decisions_module.router)
app.include_router(roster_module.router)
app.include_router(experiments_module.router)
app.include_router(injuries_module.router)
app.include_router(ai_module.router)
app.include_router(race_plans_module.router)
app.include_router(nutrition_module.router)
app.include_router(food_module.router)
app.include_router(wellness_module.router)
app.include_router(plans_module.router)
app.include_router(coll_module.router)
app.include_router(ask_module.router)
app.include_router(travel_module.router)
app.include_router(statements_module.router)
app.include_router(vehicles_module.router)

_photos_dir = ROOT / "data" / "photos"
_photos_dir.mkdir(parents=True, exist_ok=True)
app.mount("/photos", StaticFiles(directory=str(_photos_dir)), name="photos")


@app.on_event("startup")
def _run_migrations() -> None:
    """Ensure all DB tables exist. Safe to run on every startup."""
    from infrastructure.db.migrate_screen_time import run as _migrate_screen_time
    _migrate_screen_time()
    from infrastructure.db.migrate_add_error_log import migrate as _migrate_error_log
    _migrate_error_log()
    from infrastructure.db.migrate_load_index_and_decisions import migrate as _migrate_h1_h3
    _migrate_h1_h3()
    from infrastructure.db.migrate_intraday_hr import migrate as _migrate_intraday_hr
    _migrate_intraday_hr()
    from infrastructure.db.migrate_injuries import migrate as _migrate_injuries
    from infrastructure.db.connection import get_connection as _get_conn
    _conn = _get_conn()
    _migrate_injuries(_conn)
    _conn.close()
    from infrastructure.db.migrate_ai import migrate as _migrate_ai
    _migrate_ai()
    from infrastructure.db.migrate_race_plans import migrate as _migrate_race_plans
    _conn2 = _get_conn()
    _migrate_race_plans(_conn2)
    _conn2.close()
    from infrastructure.db.migrate_plan_session_structure import migrate as _migrate_plan_structure
    from infrastructure.db.migrate_adaptation_log import migrate as _migrate_adaptation_log
    from infrastructure.db.migrate_nutrition import migrate as _migrate_nutrition
    _conn3 = _get_conn()
    _migrate_plan_structure(_conn3)
    _migrate_adaptation_log(_conn3)
    _migrate_nutrition(_conn3)
    _conn3.close()
    from infrastructure.db.migrate_food import migrate as _migrate_food
    _conn4 = _get_conn()
    _migrate_food(_conn4)
    _conn4.close()
    from infrastructure.db.migrate_wellness import migrate as _migrate_wellness
    _conn5 = _get_conn()
    _migrate_wellness(_conn5)
    _conn5.close()
    from infrastructure.db.migrate_flight_physio import migrate as _migrate_flight_physio
    _conn6 = _get_conn()
    _migrate_flight_physio(_conn6)
    _conn6.close()
    from infrastructure.db.migrate_passenger_flights import migrate as _migrate_pax_flights
    _conn7 = _get_conn()
    _migrate_pax_flights(_conn7)
    _conn7.close()
    from domains.aviation.roster_importer import ensure_tables as _migrate_roster
    _conn_r = _get_conn()
    _migrate_roster(_conn_r)
    _conn_r.close()
    from infrastructure.db.migrate_settings import migrate as _migrate_settings
    _conn8 = _get_conn()
    _migrate_settings(_conn8)
    _conn8.close()
    from infrastructure.db.migrate_trip_return_date import migrate as _migrate_trip_return
    _conn9 = _get_conn()
    _migrate_trip_return(_conn9)
    _conn9.close()
    from infrastructure.db.migrate_home_places import migrate as _migrate_home_places
    _conn10 = _get_conn()
    _migrate_home_places(_conn10)
    _conn10.close()
    from infrastructure.db.migrate_aerolink_operator import migrate as _migrate_aerolink_op
    _conn11 = _get_conn()
    _migrate_aerolink_op(_conn11)
    _conn11.close()
    from infrastructure.db.migrate_plans import migrate as _migrate_plans
    _conn12 = _get_conn()
    _migrate_plans(_conn12)
    _conn12.close()
    from domains.insights.wrapped import ensure as _wrapped_ensure
    from domains.training.bikes import seed as _bikes_seed
    _conn_w = _get_conn()
    _wrapped_ensure(_conn_w)
    _bikes_seed(_conn_w)          # tables + the bikes of the history so far, once
    from domains.shows import store as _shows_store
    _shows_store.ensure(_conn_w)  # start/end dates, covers, 1–5 stars (once)
    _conn_w.close()

    def _shows_covers() -> None:  # posters for titles never looked up — off the startup path
        _c = _get_conn()
        try:
            _shows_store.backfill_covers(_c)
        except Exception:
            pass
        finally:
            _c.close()
    import threading as _threading
    _threading.Thread(target=_shows_covers, daemon=True).start()
    from infrastructure.db.migrate_travel import migrate as _migrate_travel
    _conn_t = _get_conn()
    _migrate_travel(_conn_t)
    _conn_t.close()
    from infrastructure.db.migrate_zero_moving_time import migrate as _migrate_zero_moving
    _conn13 = _get_conn()
    _migrate_zero_moving(_conn13)
    _conn13.close()
    from infrastructure.db.migrate_drop_old_groceries import migrate as _drop_old_groceries
    _conn14 = _get_conn()
    _drop_old_groceries(_conn14)
    _conn14.close()
    from infrastructure.db.migrate_race_targets import migrate as _migrate_race_targets
    _conn15 = _get_conn()
    _migrate_race_targets(_conn15)
    _conn15.close()
    from infrastructure.db.migrate_live_cues import migrate as _migrate_live_cues
    _conn16 = _get_conn()
    _migrate_live_cues(_conn16)
    _conn16.close()
    from infrastructure.db.migrate_coll import migrate as _migrate_coll
    _conn_c = _get_conn()
    _migrate_coll(_conn_c)
    from domains.coll import courses as _coll_courses
    if _coll_courses.needs_build(_conn_c):          # builds interrupted by a restart / power cut
        _coll_courses.kick()
    _conn_c.close()
    from infrastructure.db.migrate_ask import migrate as _migrate_ask
    _conn_a = _get_conn()
    _migrate_ask(_conn_a)
    _conn_a.close()
    from infrastructure.db.migrate_hr_zones import migrate as _migrate_hr_zones
    _conn17 = _get_conn()
    _migrate_hr_zones(_conn17)
    _conn17.close()
    from domains.training.vo2_boost import apply_all as _vo2_boost     # weekly VO2 boost into the live plan
    _conn18 = _get_conn()
    _vo2_boost(_conn18)
    _conn18.close()
    from infrastructure.db.migrate_sleep_hrv import migrate as _migrate_sleep_hrv
    _conn_s = _get_conn()
    _migrate_sleep_hrv(_conn_s)
    _conn_s.close()
    # activities on the local day (not GMT), one copy per workout, plan sessions re-matched — idempotent
    from domains.health import activity_dates as _activity_dates
    from domains.training.est_power import ensure_gear as _ensure_gear
    _conn19 = _get_conn()
    try:
        _ensure_gear(_conn19)
        _activity_dates.ensure_tables(_conn19)
        from domains.health.activity_remove import ensure_table as _ensure_removed
        _ensure_removed(_conn19)
        _activity_dates.repair(_conn19, log=lambda m: print(f"[startup] {m}"))
    except Exception as e:                       # noqa: BLE001 — never block the API on a repair
        print(f"[startup] activity repair failed: {e}")
    _conn19.close()
    # training plan: routed template long rides (course rehearsals) get their GPX — idempotent
    try:
        from domains.training import plan_routes as _plan_routes
        _cpr = _get_conn()
        print(f"[startup] plan routes: {_plan_routes.sync(_cpr)}")
        from domains.training import session_fit as _session_fit
        print(f"[startup] sessions lengthened to their steps: {_session_fit.repair(_cpr)}")
        print(f"[startup] test sessions back to their own length: {_session_fit.tests_own_length(_cpr)}")
        _cpr.close()
    except Exception as e:                       # noqa: BLE001 — never block the API on it
        print(f"[startup] plan routes failed: {e}")
    # court / gym sessions count their whole duration (not Garmin's moving time) — once, off the request path
    import threading as _th_at
    from domains.health.activity_time import repair_in_background as _activity_time_repair
    _th_at.Thread(target=_activity_time_repair, daemon=True, name="activity-time").start()
    # money.db: all CREATE ... IF NOT EXISTS (receipts tables etc.) — idempotent
    from domains.money.money_db import init_money_db as _init_money_db
    _init_money_db()
    # chess.db: CREATE ... IF NOT EXISTS + the two accounts — idempotent
    try:
        from domains.chess.db import init_chess_db as _init_chess_db
        _init_chess_db()
    except Exception as e:                       # noqa: BLE001 — never block the API on it
        print(f"[startup] chess.db init failed: {e}")
    # vehicle routes: days not read yet by the current reader (routes.READER) — off the request path
    import threading as _threading
    from domains.vehicles.routes import refresh_in_background as _vehicle_refresh
    _threading.Thread(target=_vehicle_refresh, daemon=True, name="vehicle-routes").start()
    # locations: which old pings were only passing through (not places) — once, then only new days
    from domains.locations.passing import backfill_in_background as _passing_backfill, ensure_column as _passing_col
    try:
        from domains.locations.overland_process import _conn as _loc_conn
        _lc = _loc_conn()
        _passing_col(_lc)                        # the column first, so queries never miss it
        _lc.close()
    except Exception as e:                       # noqa: BLE001
        print(f"[startup] tracks.passing: {e}")
    _threading.Thread(target=_passing_backfill, daemon=True, name="passing").start()


class ThemeIn(BaseModel):
    theme: str


def _read_theme() -> str:
    """Global UI theme from the DB. Single-user app → one server-side setting,
    so it's immune to browser storage eviction and identical on every device."""
    from infrastructure.db.connection import get_connection as _get_conn
    try:
        conn = _get_conn()
        row = conn.execute("SELECT value FROM app_settings WHERE key='theme'").fetchone()
        conn.close()
        if row and row["value"] in ("light", "dark"):
            return row["value"]
    except Exception:
        pass
    return "dark"


@app.get("/settings/theme")
def get_theme():
    return {"theme": _read_theme()}


@app.post("/settings/theme")
def set_theme(body: ThemeIn):
    from infrastructure.db.connection import get_connection as _get_conn
    theme = body.theme if body.theme in ("light", "dark") else "dark"
    conn = _get_conn()
    conn.execute(
        "INSERT INTO app_settings (key, value) VALUES ('theme', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (theme,),
    )
    conn.commit()
    conn.close()
    return {"theme": theme}


@app.get("/")
def root():
    return {
        "service": "daybook-api",
        "version": VERSION,
        "status": "ok",
        "docs": "/docs",
    }


# After pulling new activities: route + second-by-second streams, then the metrics
# built on them (hrTSS, zones, analysis, strain) and fitness — the same chain the
# nightly job runs, limited to the last 2 days so a ride is complete right away.
_POST_ACTIVITY_STEPS = (
    ["-m", "domains.health.garmin.garmin_activity_detail_sync", "--days", "2", "--fetch-streams", "--skip-physio"],
    ["-m", "domains.health.compute_activity_metrics", "--days", "2"],
    ["-m", "domains.health.activity_analysis", "--days", "2"],
    ["-m", "domains.locations.cols"],
    ["-m", "domains.locations.climbs"],
    ["-m", "domains.health.compute_training_load"],
    ["-m", "domains.training.blocks", "--settle"],
)


def _run_post_activity() -> str | None:
    error = None
    for args in _POST_ACTIVITY_STEPS:
        try:
            r = subprocess.run([sys.executable, *args], cwd=str(ROOT), capture_output=True, timeout=300)
            if r.returncode != 0 and error is None:
                error = (r.stderr or b"").decode(errors="replace")[-500:] or f"exit {r.returncode}"
        except Exception as e:
            error = error or str(e)
    return error


def _run_garmin_sync() -> None:
    subprocess.run(
        [sys.executable, "-m", "domains.health.garmin.garmin_sync"],
        cwd=str(ROOT),
        capture_output=True,
    )
    _run_post_activity()


@app.post("/sync/garmin")
def sync_garmin(background: BackgroundTasks):
    """Trigger an incremental Garmin sync in the background."""
    background.add_task(_run_garmin_sync)
    return {"status": "started"}


def _run_full_refresh(day: str) -> None:
    """On-demand 'sync now': pull the day's full Garmin picture in one shot.

    Runs the incremental activity/sleep/stats sync, then force-refreshes today's
    all-day wellness (stress / Body Battery) and intraday HR so a just-finished
    workout and the latest stress/energy show up immediately. A 'manual' row in
    sync_status is stamped at the very end so the UI can detect completion by
    watching its last_success_at advance.
    """
    from datetime import datetime as _dt, timezone as _tz
    steps = (
        [sys.executable, "-m", "domains.health.garmin.garmin_sync"],
        [sys.executable, "-m", "domains.health.garmin.wellness_sync", "--date", day, "--force"],
        [sys.executable, "-m", "domains.health.garmin.intraday_hr_sync", "--date", day, "--force"],
    )
    error: str | None = None
    for cmd in steps:
        try:
            r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, timeout=300)
            if r.returncode != 0 and error is None:
                error = (r.stderr or b"").decode(errors="replace")[-500:] or f"exit {r.returncode}"
        except Exception as e:  # timeout / spawn failure — keep going, record first
            if error is None:
                error = str(e)
    post_error = _run_post_activity()          # always — a hiccup above shouldn't leave the ride half-synced
    error = error or post_error
    # Completion beacon (best-effort — a failed sync still stamps last_attempt).
    try:
        from infrastructure.db.connection import get_connection as _get_conn
        now = _dt.now(_tz.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn = _get_conn()
        conn.execute(
            """
            INSERT INTO sync_status (source, last_attempt_at, last_success_at, last_error, records_synced)
            VALUES ('manual', ?, ?, ?, 0)
            ON CONFLICT(source) DO UPDATE SET
                last_attempt_at = excluded.last_attempt_at,
                last_success_at = CASE WHEN ? THEN excluded.last_success_at ELSE last_success_at END,
                last_error      = excluded.last_error
            """,
            (now, None if error else now, error, 0 if error else 1),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass


@app.post("/sync/now")
def sync_now(background: BackgroundTasks, date: str | None = None):
    """Force-refresh the day's Garmin data now (activities + stress/energy/HR)."""
    from datetime import date as _date
    day = date or _date.today().isoformat()
    background.add_task(_run_full_refresh, day)
    return {"status": "started", "date": day}


def _run_strava_sync() -> None:
    subprocess.run(
        [sys.executable, "-m", "domains.health.strava.strava_sync"],
        cwd=str(ROOT),
        capture_output=True,
    )


@app.post("/sync/strava")
def sync_strava(background: BackgroundTasks):
    """Trigger an incremental Strava enrichment sync in the background."""
    background.add_task(_run_strava_sync)
    return {"status": "started"}


def _run_aviation_import() -> None:
    subprocess.run(
        [sys.executable, "-m", "domains.aviation.importers.full_csv_importer"],
        cwd=str(ROOT),
        capture_output=True,
    )


@app.post("/sync/aviation")
def sync_aviation(background: BackgroundTasks):
    """Re-import Full.csv into the flights table in the background."""
    background.add_task(_run_aviation_import)
    return {"status": "started"}


def _run_weather_sync_today() -> None:
    from datetime import date as _date, timedelta
    today = _date.today().isoformat()
    week_ago = (_date.today() - timedelta(days=6)).isoformat()
    subprocess.run(
        [sys.executable, "-m", "domains.weather.weather_sync", week_ago, today],
        cwd=str(ROOT),
        capture_output=True,
    )


@app.post("/sync/weather")
def sync_weather(background: BackgroundTasks):
    """Trigger a weather sync for the past 7 days in the background."""
    background.add_task(_run_weather_sync_today)
    return {"status": "started"}


@app.get("/sync/status")
def get_sync_status():
    """Return last sync attempt/success times for each source."""
    from infrastructure.db.connection import get_connection as _get_conn
    conn = _get_conn()
    rows = conn.execute("SELECT * FROM sync_status ORDER BY source").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/strava/auth-url")
def strava_auth_url():
    """Return the Strava OAuth authorization URL for first-time setup."""
    import os
    client_id = os.getenv("STRAVA_CLIENT_ID", "")
    if not client_id:
        return {"error": "STRAVA_CLIENT_ID not set in .env"}
    redirect_uri = os.getenv("STRAVA_REDIRECT_URI", "http://localhost:8000/strava/callback")
    url = (
        f"https://www.strava.com/oauth/authorize"
        f"?client_id={client_id}"
        f"&redirect_uri={redirect_uri}"
        f"&response_type=code"
        f"&approval_prompt=auto"
        f"&scope=activity:read_all"
    )
    return {"auth_url": url}


@app.get("/strava/callback")
def strava_callback(code: str):
    """Exchange OAuth code for tokens. Open this URL in a browser after authorizing."""
    from domains.health.strava.strava_client import exchange_code
    try:
        tokens = exchange_code(code)
        return {
            "status": "ok",
            "message": "Strava tokens saved. You can now run make sync-strava.",
            "athlete": tokens.get("athlete", {}).get("firstname", ""),
        }
    except Exception as e:
        return {"status": "error", "detail": str(e)}
