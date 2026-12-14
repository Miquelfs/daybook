"""
Plan ahead — goals with automatic progress, tasks, notes that resurface, birthdays.

GET    /goals                — goals with computed progress (?year=)
GET    /goals/meta           — progress sources (metrics) and the years to offer
POST   /goals                — new goal
PATCH  /goals/{id}           — edit / mark done / drop
DELETE /goals/{id}
GET    /tasks                — ?status=open|done|all  &kind=task|note  &done_on=YYYY-MM-DD  &area=
POST   /tasks
PATCH  /tasks/{id}           — edit; done_at=null re-opens
POST   /tasks/{id}/complete  — done (a repeating task re-arms at its next date)
DELETE /tasks/{id}
GET    /plan/area/{area}     — open tasks, notes and this year's goals for one page (money, health, …)
GET    /habits               — tracked habits (pinned · goal · experiment): last 7 days, streaks, 30-day rate
GET    /habits/explore       — every tag ever logged, to look back at any of them
POST   /habits/{slug}/track  — pin a tag as a habit (DELETE unpins)
GET    /habits/{slug}        — one tag for a year (?year=): calendar, months, weekdays, streaks
GET    /companions/activity/{id}, /companions/trip/{start}/{end}  — who it was with (PUT {contact_ids})
GET    /people               — everyone, with days together this year / all time (for search)
GET    /people/{id}          — one person for a year (?year=): calendar, frequency, what you do together
GET    /planned-trips        — trips ahead (POST to plan one; GET / PATCH / DELETE /planned-trips/{id})
PUT    /planned-trips/{id}/days/{date}       — the one-line outline for a day of the trip
GET    /planned-trips/for-trip/{start}/{end} — the plan a detected trip came from
GET    /planned-trips/{id}/board             — bookings by day + the ride, sleep and spending of each day
POST   /planned-trips/{id}/items             — a booking / to-do on the board (PATCH / DELETE /planned-trip-items/{id})
POST   /planned-trips/{id}/import            — load a Notion board CSV export ({csv})
GET    /calendar/marks       — ?month=YYYY-MM[&plan=1]: trips, events, achievements, birthdays per day
                               (+ tasks, notes, goal deadlines with plan=1 — Plan → Calendar)
GET    /birthdays            — everyone with a birthday, soonest first
GET    /agenda               — the Today strip: overdue / today / coming up / notes / birthdays / goals
"""

import re
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Iterator

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from domains.plans import agenda as agenda_mod
from domains.plans import calendar as calendar_mod
from domains.plans import companions as companions_mod
from domains.plans import goals as goals_mod
from domains.plans import habits as habits_mod
from domains.plans import people as people_mod
from domains.plans import planned_trips as trips_mod
from domains.plans import trip_board
from domains.plans.metrics import METRICS, Ctx, catalog
from infrastructure.api.db import get_db
from infrastructure.api.models.plans import (
    AgendaOut, AreaPlanOut, BirthdayOut, GoalIn, GoalOut, GoalPatch, GoalsBrief, GoalsMeta,
    TaskComplete, TaskIn, TaskOut, TaskPatch,
)

router = APIRouter(tags=["plans"])

DB = Annotated[sqlite3.Connection, Depends(get_db)]

GOAL_STATUSES = ("active", "done", "dropped")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")              # task due_time, HH:MM
FIRST_YEAR = 2026            # the daybook's first full year — no goals view before it
_LOCATIONS_DB = Path(__file__).parents[2] / "db" / "locations.db"


def _iso(value: str | None, field: str) -> str | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise HTTPException(status_code=422, detail=f"{field} must be YYYY-MM-DD")


@contextmanager
def _ctx(conn: sqlite3.Connection) -> Iterator[Ctx]:
    """Progress context: money.db / locations.db open only if a goal needs them."""
    opened: dict[str, sqlite3.Connection | None] = {}

    def money():
        if "money" not in opened:
            from infrastructure.db.money_connection import get_money_connection
            try:
                opened["money"] = get_money_connection()
            except Exception:
                opened["money"] = None
        return opened["money"]

    def locations():
        if "loc" not in opened:
            opened["loc"] = None
            if _LOCATIONS_DB.exists() and _LOCATIONS_DB.stat().st_size > 0:
                c = sqlite3.connect(f"file:{_LOCATIONS_DB}?mode=ro", uri=True, timeout=10)
                c.row_factory = sqlite3.Row
                opened["loc"] = c
        return opened["loc"]

    def chess():
        if "chess" not in opened:
            opened["chess"] = None
            from domains.chess.db import db_path
            path = db_path()
            if path.exists() and path.stat().st_size > 0:
                c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
                c.row_factory = sqlite3.Row
                opened["chess"] = c
        return opened["chess"]

    def net_worth():
        """Same figure as Money → total net worth (holdings + liquid accounts)."""
        from infrastructure.api.routers.money import portfolio_overview
        m = money()
        return portfolio_overview(m).total_net_worth_eur if m is not None else None

    try:
        yield Ctx(conn, money=money, locations=locations, chess=chess, net_worth=net_worth)
    finally:
        for c in opened.values():
            if c is not None:
                c.close()


def _goal_out(conn: sqlite3.Connection, goal_id: int) -> GoalOut:
    row = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Goal not found")
    with _ctx(conn) as ctx:
        return GoalOut(**goals_mod.progress(ctx, dict(row), date.today()))


def _check_goal(fields: dict) -> None:
    if "metric" in fields and fields["metric"] not in METRICS:
        raise HTTPException(status_code=422, detail=f"unknown metric {fields['metric']!r}")
    metric = METRICS.get(fields.get("metric") or "manual", METRICS["manual"])[0]
    if metric.param and not fields.get("metric_param"):
        raise HTTPException(status_code=422, detail=f"{metric.label} needs a {metric.param}")
    if "status" in fields and fields["status"] not in GOAL_STATUSES:
        raise HTTPException(status_code=422, detail="status must be active, done or dropped")
    if "title" in fields and not (fields["title"] or "").strip():
        raise HTTPException(status_code=422, detail="title cannot be empty")


def _check_task(fields: dict) -> None:
    if "kind" in fields and fields["kind"] not in agenda_mod.KINDS:
        raise HTTPException(status_code=422, detail="kind must be task or note")
    if fields.get("repeat") is not None and fields["repeat"] not in agenda_mod.REPEATS:
        raise HTTPException(status_code=422, detail="repeat must be weekly, monthly or yearly")
    if fields.get("repeat") and not fields.get("due_date", True):
        raise HTTPException(status_code=422, detail="a repeating task needs a due date")
    if "title" in fields and not (fields["title"] or "").strip():
        raise HTTPException(status_code=422, detail="title cannot be empty")
    t = fields.get("due_time")
    if t is not None:
        if not _TIME.match(t):
            raise HTTPException(status_code=422, detail="due_time must be HH:MM")
        if not fields.get("due_date", True):
            raise HTTPException(status_code=422, detail="a time needs a due date")


# ── Goals ────────────────────────────────────────────────────────────────────

@router.get("/goals/meta", response_model=GoalsMeta)
def goals_meta(conn: DB):
    return GoalsMeta(metrics=catalog(), years=goals_mod.years(conn, FIRST_YEAR, date.today()))


@router.get("/goals", response_model=list[GoalOut])
def list_goals(conn: DB, year: int | None = Query(None)):
    with _ctx(conn) as ctx:
        return [GoalOut(**g) for g in goals_mod.list_with_progress(ctx, date.today(), year)]


@router.post("/goals", response_model=GoalOut, status_code=201)
def create_goal(body: GoalIn, conn: DB):
    _check_goal(body.model_dump())
    start = _iso(body.start_date, "start_date")                 # optional — no start → counts from 1 Jan
    deadline = _iso(body.deadline, "deadline") or goals_mod.period_end(
        date.fromisoformat(start) if start else date.today()).isoformat()
    if start and deadline < start:
        raise HTTPException(status_code=422, detail="deadline is before start_date")
    cur = conn.execute(
        """INSERT INTO goals (title, emoji, area, priority, start_date, deadline, metric,
                              metric_param, target, baseline, current, notes)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (body.title.strip(), body.emoji, body.area, body.priority, start, deadline,
         body.metric, body.metric_param, body.target, body.baseline, body.current, body.notes),
    )
    conn.commit()
    return _goal_out(conn, cur.lastrowid)


@router.patch("/goals/{goal_id}", response_model=GoalOut)
def update_goal(goal_id: int, body: GoalPatch, conn: DB):
    row = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Goal not found")
    updates = body.model_dump(exclude_unset=True)
    _check_goal({**dict(row), **updates} if "metric" in updates or "metric_param" in updates else updates)
    for f in ("start_date", "deadline"):
        if f in updates:
            updates[f] = _iso(updates[f], f)
    if "status" in updates:
        updates["completed_at"] = date.today().isoformat() if updates["status"] == "done" else None
    if updates:
        conn.execute(
            f"UPDATE goals SET {', '.join(f'{k}=?' for k in updates)} WHERE id=?",
            [*updates.values(), goal_id],
        )
        conn.commit()
    return _goal_out(conn, goal_id)


@router.delete("/goals/{goal_id}", status_code=204)
def delete_goal(goal_id: int, conn: DB):
    conn.execute("DELETE FROM goals WHERE id=?", (goal_id,))
    conn.commit()


# ── Tasks ────────────────────────────────────────────────────────────────────

def _task_out(conn: sqlite3.Connection, task_id: int) -> TaskOut:
    row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return TaskOut(**dict(row))


@router.get("/tasks", response_model=list[TaskOut])
def list_tasks(
    conn: DB,
    status: str = Query("open", pattern="^(open|done|all)$"),
    kind: str | None = Query(None, pattern="^(task|note)$"),
    done_on: str | None = Query(None, description="Only tasks completed on this date"),
    area: str | None = Query(None),
):
    where, params = [], []
    if done_on:
        where.append("done_at = ?")
        params.append(_iso(done_on, "done_on"))
    elif status == "open":
        where.append("done_at IS NULL")
    elif status == "done":
        where.append("done_at IS NOT NULL")
    if kind:
        where.append("kind = ?")
        params.append(kind)
    if area:
        where.append("area = ?")
        params.append(area)
    sql = "SELECT * FROM tasks" + (f" WHERE {' AND '.join(where)}" if where else "")
    order = " ORDER BY done_at DESC, id DESC" if status == "done" or done_on else \
            " ORDER BY due_date IS NULL, due_date, due_time IS NOT NULL, due_time, id"
    return [TaskOut(**dict(r)) for r in conn.execute(sql + order, params).fetchall()]


@router.post("/tasks", response_model=TaskOut, status_code=201)
def create_task(body: TaskIn, conn: DB):
    _check_task(body.model_dump())
    cur = conn.execute(
        """INSERT INTO tasks (title, notes, kind, due_date, due_time, remind_days, repeat, area, goal_id, planned_trip_id)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (body.title.strip(), body.notes, body.kind, _iso(body.due_date, "due_date"), body.due_time,
         body.remind_days, body.repeat, body.area, body.goal_id, body.planned_trip_id),
    )
    conn.commit()
    return _task_out(conn, cur.lastrowid)


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: int, body: TaskPatch, conn: DB):
    row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Task not found")
    updates = body.model_dump(exclude_unset=True)
    _check_task({**dict(row), **updates})
    for f in ("due_date", "done_at"):
        if f in updates:
            updates[f] = _iso(updates[f], f)
    if updates:
        conn.execute(
            f"UPDATE tasks SET {', '.join(f'{k}=?' for k in updates)} WHERE id=?",
            [*updates.values(), task_id],
        )
        conn.commit()
    return _task_out(conn, task_id)


@router.post("/tasks/{task_id}/complete", response_model=TaskOut)
def complete_task(task_id: int, body: TaskComplete, conn: DB):
    on = date.fromisoformat(_iso(body.date, "date") or date.today().isoformat())
    row = agenda_mod.complete(conn, task_id, on)
    if row is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return TaskOut(**row)


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: int, conn: DB):
    conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))
    conn.commit()


# ── Per-page plan / birthdays / agenda ───────────────────────────────────────

def _live_goals(ctx: Ctx, today: date) -> list[dict]:
    """Active goals running now (this year's, already started)."""
    return [g for g in goals_mod.list_with_progress(ctx, today, today.year)
            if g["status"] == "active" and goals_mod.effective_start(g, today) <= today]


@router.get("/plan/area/{area}", response_model=AreaPlanOut)
def area_plan(area: str, conn: DB):
    today = date.today()
    rows = conn.execute(
        "SELECT * FROM tasks WHERE done_at IS NULL AND area=? ORDER BY due_date IS NULL, due_date, id", (area,)
    ).fetchall()
    with _ctx(conn) as ctx:
        goals = [g for g in _live_goals(ctx, today) if g["area"] == area]
    return AreaPlanOut(area=area, tasks=[TaskOut(**dict(r)) for r in rows], goals=[GoalOut(**g) for g in goals])


@router.get("/habits")
def list_habits(conn: DB):
    return habits_mod.overview(conn, date.today())


@router.get("/habits/explore")
def explore_habits(conn: DB):
    return habits_mod.explore(conn, date.today())


@router.post("/habits/{slug}/track", status_code=204)
def track_habit(slug: str, conn: DB):
    if not habits_mod.set_tracked(conn, slug, True):
        raise HTTPException(status_code=404, detail="Tag not found")


@router.delete("/habits/{slug}/track", status_code=204)
def untrack_habit(slug: str, conn: DB):
    if not habits_mod.set_tracked(conn, slug, False):
        raise HTTPException(status_code=404, detail="Tag not found")


@router.get("/habits/{slug}")
def habit_detail(slug: str, conn: DB, year: int | None = Query(None)):
    today = date.today()
    out = habits_mod.detail(conn, slug, year or today.year, today)
    if out is None:
        raise HTTPException(status_code=404, detail="Habit not found")
    return out


@router.get("/people")
def list_people(conn: DB):
    return people_mod.directory(conn, date.today())


@router.get("/people/{contact_id}")
def person(contact_id: int, conn: DB, year: int | None = Query(None)):
    today = date.today()
    out = people_mod.profile(conn, contact_id, year or today.year, today)
    if out is None:
        raise HTTPException(status_code=404, detail="Person not found")
    return out


class WithIn(BaseModel):
    contact_ids: list[int]


class PlannedTripIn(BaseModel):
    name: str | None = None
    destination: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    notes: str | None = None
    budget: float | None = None
    currency: str | None = None
    fx_rate: float | None = None
    contact_ids: list[int] | None = None


class TripItemIn(BaseModel):
    name: str | None = None
    kinds: str | None = None
    date: str | None = None
    end_date: str | None = None
    place: str | None = None
    price_eur: float | None = None
    price_local: float | None = None
    paid_eur: float | None = None
    booked: bool | None = None
    notes: str | None = None
    url: str | None = None


class TripImportIn(BaseModel):
    csv: str


class DayNoteIn(BaseModel):
    note: str | None = None


def _check_trip(fields: dict) -> dict:
    for f in ("start_date", "end_date"):
        if f in fields:
            fields[f] = _iso(fields[f], f)
    if fields.get("start_date") and fields.get("end_date") and fields["end_date"] < fields["start_date"]:
        raise HTTPException(status_code=422, detail="end_date is before start_date")
    if "name" in fields and not (fields["name"] or "").strip():
        raise HTTPException(status_code=422, detail="name cannot be empty")
    return fields


@router.get("/planned-trips")
def list_planned_trips(conn: DB):
    return trips_mod.upcoming(conn, date.today())


@router.post("/planned-trips", status_code=201)
def create_planned_trip(body: PlannedTripIn, conn: DB):
    fields = _check_trip(body.model_dump(exclude={"contact_ids"}, exclude_none=True))
    if not all(fields.get(f) for f in ("name", "start_date", "end_date")):
        raise HTTPException(status_code=422, detail="name, start_date and end_date are required")
    pid = trips_mod.save(conn, fields, body.contact_ids)
    return trips_mod.get(conn, pid, date.today())


@router.get("/planned-trips/for-trip/{start}/{end}")
def planned_for_trip(start: str, end: str, conn: DB):
    return trips_mod.for_trip(conn, _iso(start, "start"), _iso(end, "end"), date.today())


@router.get("/planned-trips/{planned_id}")
def planned_trip_detail(planned_id: int, conn: DB):
    out = trips_mod.detail(conn, planned_id, date.today())
    if out is None:
        raise HTTPException(status_code=404, detail="Planned trip not found")
    return out


@router.put("/planned-trips/{planned_id}/days/{day}", status_code=204)
def set_planned_day(planned_id: int, day: str, body: DayNoteIn, conn: DB):
    trip = trips_mod.get(conn, planned_id, date.today())
    if trip is None:
        raise HTTPException(status_code=404, detail="Planned trip not found")
    d = _iso(day, "day")
    if not trip["start_date"] <= d <= trip["end_date"]:
        raise HTTPException(status_code=422, detail="day is outside the trip")
    trips_mod.set_day(conn, planned_id, d, body.note)


@router.get("/planned-trips/{planned_id}/board")
def planned_trip_board(planned_id: int, conn: DB):
    trip = trips_mod.detail(conn, planned_id, date.today())
    if trip is None:
        raise HTTPException(status_code=404, detail="Planned trip not found")
    with _ctx(conn) as ctx:
        return trip_board.board(conn, trip, ctx.money(), date.today())


def _item_fields(body: TripItemIn, partial: bool) -> dict:
    fields = body.model_dump(exclude_unset=partial)
    for f in ("date", "end_date"):
        if fields.get(f):
            fields[f] = _iso(fields[f], f)
    if "name" in fields and not (fields["name"] or "").strip():
        raise HTTPException(status_code=422, detail="name cannot be empty")
    return fields


@router.post("/planned-trips/{planned_id}/items", status_code=201)
def add_trip_item(planned_id: int, body: TripItemIn, conn: DB):
    if trips_mod.get(conn, planned_id, date.today()) is None:
        raise HTTPException(status_code=404, detail="Planned trip not found")
    fields = {k: v for k, v in _item_fields(body, False).items() if v is not None}
    if not fields.get("name"):
        raise HTTPException(status_code=422, detail="name is required")
    return {"id": trip_board.save_item(conn, planned_id, fields)}


@router.patch("/planned-trip-items/{item_id}", status_code=204)
def update_trip_item(item_id: int, body: TripItemIn, conn: DB):
    if conn.execute("SELECT 1 FROM planned_trip_cards WHERE id=?", (item_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="Item not found")
    trip_board.save_item(conn, 0, _item_fields(body, True), item_id)


@router.delete("/planned-trip-items/{item_id}", status_code=204)
def delete_trip_item(item_id: int, conn: DB):
    trip_board.delete_item(conn, item_id)


@router.post("/planned-trips/{planned_id}/import")
def import_trip_board(planned_id: int, body: TripImportIn, conn: DB):
    try:
        return trip_board.import_notion_csv(conn, planned_id, body.csv)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.patch("/planned-trips/{planned_id}")
def update_planned_trip(planned_id: int, body: PlannedTripIn, conn: DB):
    current = trips_mod.get(conn, planned_id, date.today())
    if current is None:
        raise HTTPException(status_code=404, detail="Planned trip not found")
    fields = body.model_dump(exclude={"contact_ids"}, exclude_unset=True)
    _check_trip({**{k: current[k] for k in ("start_date", "end_date")}, **fields})
    trips_mod.save(conn, _check_trip(fields), body.contact_ids, planned_id)
    return trips_mod.get(conn, planned_id, date.today())


@router.delete("/planned-trips/{planned_id}", status_code=204)
def delete_planned_trip(planned_id: int, conn: DB):
    trips_mod.delete(conn, planned_id)


@router.get("/companions/activity/{activity_id}")
def get_activity_with(activity_id: str, conn: DB):
    return companions_mod.activity_with(conn, activity_id)


@router.put("/companions/activity/{activity_id}")
def put_activity_with(activity_id: str, body: WithIn, conn: DB):
    out = companions_mod.set_activity_with(conn, activity_id, body.contact_ids)
    if out is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    return out


@router.get("/companions/trip/{start}/{end}")
def get_trip_with(start: str, end: str, conn: DB):
    return companions_mod.trip_with(conn, _iso(start, "start"), _iso(end, "end"))


@router.put("/companions/trip/{start}/{end}")
def put_trip_with(start: str, end: str, body: WithIn, conn: DB):
    return companions_mod.set_trip_with(conn, _iso(start, "start"), _iso(end, "end"), body.contact_ids)


@router.get("/now")
def get_now(conn: DB, day: str = Query(..., alias="date"), time: str = Query(..., pattern=r"^\d{2}:\d{2}$")):
    """Today's "what now?": the headline for this moment and up to three things next."""
    from domains.plans.now import now
    return now(conn, _iso(day, "date"), time)


@router.get("/calendar/marks")
def calendar_marks(conn: DB, month: str = Query(..., pattern=r"^\d{4}-\d{2}$"), plan: bool = Query(False)):
    y, m = int(month[:4]), int(month[5:])
    if not 1 <= m <= 12:
        raise HTTPException(status_code=422, detail="month must be YYYY-MM")
    return calendar_mod.month_marks(conn, y, m, plan)


@router.get("/birthdays", response_model=list[BirthdayOut])
def list_birthdays(conn: DB):
    return [BirthdayOut(**b) for b in agenda_mod.birthdays(conn, date.today())]


@router.get("/agenda", response_model=AgendaOut)
def get_agenda(conn: DB, day: str | None = Query(None, alias="date")):
    today = date.fromisoformat(_iso(day, "date") or date.today().isoformat())
    a = agenda_mod.agenda(conn, today)

    # Goals running now: on-track count, the ones slipping, deadlines within 30 days.
    soon = (today + timedelta(days=30)).isoformat()
    with _ctx(conn) as ctx:
        live = _live_goals(ctx, today)
    brief = GoalsBrief(
        on_track=sum(g["state"] in ("on_track", "achieved") for g in live),
        total=len(live),
        behind=[GoalOut(**g) for g in live if g["state"] in ("behind", "overdue")],
        due_soon=[GoalOut(**g) for g in live
                  if g["deadline"] and today.isoformat() <= g["deadline"] <= soon
                  and g["state"] not in ("achieved", "behind", "overdue")],
    )
    trips = [t for t in trips_mod.upcoming(conn, today) if t["days_until"] <= 60]
    return AgendaOut(**a, goals=brief, trips=trips)

