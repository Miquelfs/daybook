# Daybook — Claude Guidelines

## Pi Deployment Workflow

Claude cannot SSH to the Pi directly. Always provide commands for the user to run in their terminal.

**Build the frontend on the Mac, never on the Pi.** The Pi (1 CPU, ~384 MB heap cap) cannot build Next.js — an on-Pi `npm run build` OOM-thrashes it into unresponsiveness (SSH times out, needs a physical power-cycle). The `daybook-web` systemd service just runs `next start`, which serves a prebuilt `.next/`. So we build locally and ship the built `.next/`; the Pi only restarts.

**Prefer passwordless SSH-key auth (set up once).** The Pi accepts an ed25519 key, so `rsync`/`scp`/`ssh` run with no password prompt. This is the fix for the intermittent deploy drops (`Connection closed by port 22`, rsync `connection unexpectedly closed`) — those happen when a password is typed too slowly and the Pi closes the auth window. One-time on the Mac:
```bash
ls ~/.ssh/id_ed25519.pub || ssh-keygen -t ed25519 -C "daybook-mac"
```
```bash
ssh-copy-id pi@daybook-pi
```
```bash
ssh pi@daybook-pi "echo connected — no password"
```
(If `ssh-copy-id` is missing: `cat ~/.ssh/id_ed25519.pub | ssh pi@daybook-pi "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys"`.) Once the key is in place the deploy is prompt-free; the "one block at a time / password" caution below only applies if key auth isn't set up.

**Default: one command.** When deployment is needed, give the user:
```bash
make deploy
```
It builds the frontend on the Mac (type-checked — a type error stops the deploy), syncs code + `.env.local`, ships the prebuilt `.next`, restarts both services and health-checks them (prints the System status). It reuses one SSH connection, so without key auth there is a single password prompt. Backend/script-only changes: `make deploy-api` (no build, restarts the API). Web dependency changes: `make deploy-deps` once. Run `make test` before deploying (stdlib unittest, runs on the Mac).

**Fallback (manual, if `make deploy` itself fails):** output these commands for the user to run **one block at a time** (without a key, each of the last four prompts for the Pi password — pasting several at once can let a password prompt swallow the next line; with key auth there are no prompts). Do **not** include `#` comment lines in the blocks the user pastes — their interactive zsh does not treat `#` as a comment and it throws errors.

1. Build the frontend on the Mac (no password):
```bash
cd infrastructure/web && npm run build && cd ../..
```

2. Sync code to the Pi (excludes `.next` — shipped in step 4):
```bash
rsync -av --delete --exclude='.git' --exclude='.next' --exclude='node_modules' --exclude='__pycache__' --exclude='*.pyc' --exclude='.venv' --exclude='data/' --exclude='infrastructure/db/*.db' --exclude='infrastructure/db/*.db-wal' --exclude='infrastructure/db/*.db-shm' --exclude='infrastructure/scripts/logs/' --exclude='nohup.out' --exclude='.env' --exclude='infrastructure/docker/' . pi@daybook-pi:~/daybook/
```

3. Copy the web env:
```bash
scp infrastructure/web/.env.local pi@daybook-pi:~/daybook/infrastructure/web/.env.local
```

4. Ship the prebuilt frontend (`-z --partial` so it resumes if the link hiccups; `--delete` so old build chunks don't pile up and fill the SD card):
```bash
rsync -avz --partial --delete --timeout=120 infrastructure/web/.next/ pi@daybook-pi:~/daybook/infrastructure/web/.next/
```

5. Restart services on the Pi (no build — serves the new `.next` and applies API startup migrations):
```bash
ssh pi@daybook-pi "sudo systemctl restart daybook-api daybook-web"
```

- **No `npm install` / no build on the Pi.** The Pi already has `node_modules` for `next start`. Only when web *dependencies* change, run a one-time `ssh pi@daybook-pi "cd ~/daybook/infrastructure/web && npm install --omit=dev"`.
- If step 4's rsync drops with "connection unexpectedly closed", a stuck build is hogging RAM — clear it: `ssh pi@daybook-pi "pkill -f 'next build'; pkill -f 'npm run build'"`, then re-run step 4. If SSH itself times out, the Pi needs a physical power-cycle (services + Tailscale auto-start on boot).

The user will paste back the output for Claude to review.

**Nightly jobs & status:** every step in `daily_sync.sh` runs through `step <name> <cmd>` — a failing job no longer aborts the rest, and each outcome lands in `daybook.db → job_runs`. `/status` (and a banner on Today when anything is off) shows failing jobs, stale data, roster horizon, backups and disk. New nightly jobs must use `step`.

## Pi is the Source of Truth — Never Restore DB from Mac

The Pi holds the only copy of:
- `days` table mood/energy/notes (entered via phone questionnaire)
- `data/photos/` (uploaded from phone)
- `money.db` transactions (entered manually in Daybook; Notion is no longer used)

The rsync already excludes `*.db` files — DBs are never overwritten by normal deploys.

**Never run a DB dump from Mac → restore on Pi.** If a SQLite version mismatch occurs again, the fix is to upgrade SQLite on the Pi (`sudo apt install sqlite3`), not to restore from Mac. Restoring from Mac loses all Pi-only data (moods, photos, recent transactions).

If a schema migration is needed on Pi, write a migration script and run it on the Pi directly.

## Backups & Disk Space

The Pi's SD card is 15 GB. When it hits 100%, SQLite can't open its WAL files and **every** DB endpoint returns 500 (the browser shows "Failed to fetch" / "Waiting for API..."). First check: `ssh pi@daybook-pi "df -h /"`.

- **Pi** (`backup.sh`, cron 03:30 via `make backup-cron-install`): SQLite online-backup snapshots → `data/backups/`, keeps only 3 per DB, skips if <1.5 GB free.
- **Mac** (`pull_backups.sh`, launchd 10:00 via `make backup-pull-install`): pulls those into `~/Backups/daybook`, keeps the last 30 per DB + the first of every month forever, and sends a macOS notification if the pull fails or the Pi's newest snapshot is >3 days old. Re-run `make backup-pull-install` after editing `pull_backups.sh` (launchd runs an installed copy — it can't read `~/Desktop`).
- `make storage-report` on the Pi: space per table/folder, measured growth/day, and the date the card fills.

## Project Stack

- **Backend**: FastAPI (Python) on Raspberry Pi via Tailscale (100.67.252.76)
- **Frontend**: Next.js App Router + TanStack Query, served from Pi on port 3000
- **DB**: SQLite — `daybook.db` (main), `money.db`, `locations.db`
- **GPS**: Overland iOS → `/overland` endpoint (stores raw points only) → `overland_process.py`: today's new points every
  hourly `daily_sync` (`overland_process:today` — stops, places, passing); finished days + trips + vehicle drives once a
  night (first run from 03:00). Points newer than the last run show on the day map as one plain line (`raw_line`, `raw: true`).
  A run / ride the watch recorded while the phone stayed home (< 60 % of its track near a phone point) is added to the
  day map as its own line from the activity's polyline (`domains/locations/activity_routes.py`, `activity_route: true`,
  never joined to the phone's route, never a place) — computed on read, so every past day has it.
  - Moving pings are *passing* (`tracks.passing`, `domains/locations/passing.py`: < 3 min, faster than walking in and out, not home):
    route only — never a place, first visit, top place or marker, and not venue-geocoded (city level every 5 km). Fast stretches
    are thinned before segmenting (a point a km / a minute / a turn). Old days are backfilled on API startup.
- **Photos**: Stored in `data/photos/` on Pi, served as static files via FastAPI

## CORS & Mutations

All browser→backend mutations go through Next.js proxy routes (`/api/*`) to avoid CORS.
- Server-side fetch uses `API_INTERNAL_URL` (localhost on Pi)
- Client-side reads use `NEXT_PUBLIC_API_URL` (Tailscale IP, baked at build time)

## Tags Convention

Tags are stored in `day_tags` (join table) and managed via the TagPicker.
The legacy `days.tags` text column (`work`, `with:Name`) is still present in the DB
but tags are now the source of truth. Structured tags include:
- `work` — work day
- `candy`, `alcohol` — tracked as "negative" tags (clean streak = days without)
- All other tags (sex, nap, outdoors, social, etc.) are positive — more = better

## UI Style

One style across Daybook: follow `infrastructure/web/DESIGN.md` and build from `components/ui/kit.tsx`
(`Panel`, `Block`, `Hero`, `Stat`/`Stats`, `Chip`, `TabBar`, `Pill`). One hero number per page (`text-4xl`),
stats `text-lg`, grey uppercase section titles, amber as the only accent; no gradients, glows or oversized
cards. Anything naming a day, place, activity or trip links to it.

## Coll (the bike computer)

Coll (`~/Desktop/ciclocomputer`) syncs with Daybook through `/coll/*` (`infrastructure/api/routers/coll.py`,
`domains/coll/`, Omyra → the round Coll badge next to Log; full-page, `/omyra?tab=coll`). Contract: `ciclocomputer/docs/DAYBOOK.md`. `domains/coll/coursepack/` is
vendored from `ciclocomputer/tools/coursepack` — change it there and copy it over (the pack format is shared with
the firmware). Course builds run in their own process (`python -m domains.coll.worker`), never in the API; they report `progress_pct` (from the "roads n/N" log lines, `courses.progress_pct`) + `build_started`, shown as a bar with time left. Device
endpoints need `COLL_TOKEN` in the Pi's `.env` (not synced by deploy — `.env` is excluded). Rides Coll uploads
(`POST /coll/rides`, GPX or `.clg`; `domains/coll/rides.py`, `collog.py` vendored from `ciclocomputer/tools/`) become
`source='coll'` activities; when the watch recorded the same ride, the Garmin activity wins (`reconcile` runs after the
Garmin sync). An indoor `.clg` (trainer records: satellites byte 255, no position) is read from the log's records —
distance = trainer speed × time, no map / climbing / course — and saved as `indoor_cycling`. Coll reports what it holds at the end of each sync (`POST /coll/device`), so the Coll tab shows each route's path: imported → converted → on Coll → ridden. `make coll-device RIDES=…` on the Mac plays the device's sync against the Pi — use it to test end to end.
After a ride, `domains/coll/review.py` compares each ride of a route (Coll's or the watch's, ≥ 70 % on its line) with the
brief as it read that day — sections, climbs, fuel presses from the `.clg` — and `brief.pace` learns from the last 5.
`weather.py` (Open-Meteo, ≤ 16 days) puts the forecast along a dated route at your ETA per km; its one-liner goes to Coll in
`/coll/sync`. Device page: sync log (`coll_sync_log`, every device request), firmware over Wi-Fi (`data/coll-firmware/`,
offered in `/coll/sync`), ride screens (`settings.screens`, same grammar as `firmware/lib/core/screens.h`). Nightly:
`coll_review`, `coll_weather` steps.

## Trips & the travel journal

Trips are detected nightly (`trips`, keyed by dates and rebuilt; a run you split by hand on the trip page stays split —
`trip_splits` holds the first night of each new trip, applied on every rebuild; split/join rebuild only that window; a place added on the day map — `tracks.manual = 1`, `domains/locations/manual_places.py` — counts as a fix for where the night was spent, the safeguard for days Overland missed) or planned ahead (`planned_trips`: board, day
lines, checklist). The journal (`domains/travel/`, `/travel/*`, proxy `app/api/travel/[...path]`) adds **moments**:
title, a few lines, photos (`data/photos/moments/`, 2048 px + thumbnail). Moments are keyed by **day**, never by
trip id, so the planned trip's Journal tab and the detected trip's page show the same story. Where/when fill
themselves: the photo's EXIF GPS/time, else the Overland point nearest that minute (`place.py`); a moment logged
before Overland uploads is placed on the next read. Dropped photos group into moments (≤ 60 min, ≤ 1.5 km).
`trip_stories` (cover, summary) is keyed by the first day and found by overlap. `components/trip/TripStory.tsx`
renders it; `book.py` renders the same story as a standalone HTML book (inline SVG map, no tiles/scripts) and
the export zip (index.html + photos/ + route.gpx + trip.json) — keep the export dependency-free.

## Transfers (money.db)

A Transfer typed in the add sheet asks **From** and **To** and saves one movement as two rows (`POST /money/transactions` with
`to_account`): −amount on From, +amount on To, linked by `source_id` `transfer:<uuid>:out` / `:in`. Deleting one leg deletes
both; editing its date / name / notes / amount moves the other (amount with the opposite sign). A Transfer without `to_account`
is still a single signed row (old entries, bank-statement mirrors).

## Bank statements & vehicles (money.db)

Expenses are still typed by hand — that habit is the point. A bank export (CSV / XLSX / XLS; PDF via Claude) is only a
**check**: `domains/money/statements.py` finds the header by column names (ES/EN, signed amount or debit/credit,
Revolut fee/state), stores lines per account in `statement_lines` (fingerprint-deduped, so overlapping exports are
fine) and `reconcile()` matches them to `transactions` **on every read** (same amount ±4 days, then a near amount on a
similar name) → only in bank / amount differs / only in Daybook + the balance gap at both ends. Only hand links
(`txn_id`) and ignores are stored. Page `/money/reconcile` (proxy `app/api/money/statements/[[...path]]`).
Lines carry a `kind` (card, transfer, investment, interest, dividend, cashback, fee, tax — the bank's type column, or Claude for
PDFs, which are read in page chunks in parallel). A Trade Republic PDF has its own reader, `statement_tr.py` (word positions,
no AI, checked against the statement's summary box); Claude is only the fallback for other PDFs.
Investments match by ISIN (`isin_of`; a plan execution's ISIN comes from its holding) within 7 days / ±€1 or 5 %, and a
different fund never matches. Investment lines are filed as Finance like `plan_executor` ("DCA: <ticker>"), never mirrored —
the holding tracks the other side. `savings_plans()` (block on the reconcile page) compares the statement's plans with Daybook's
DCA plans (missing, paid from another account, amount, cadence). Balance skips are listed with the missing amount
(`balance.breaks`), and `balance.unexplained` is the part of the gap the lists don't cover. `book_plan_runs` books the statement's runs
Daybook never booked like plan executions (Finance entry + execution log, units optional); adding entries or moving
executions inside a settled period re-settles it (`_resettle`) so nothing counts twice. Closing the gap: a line logged on another account → *move it here*; *Add all*
files by kind (investment = Transfer mirrored on the matching investment account, e.g. Trade Republic Cash → Wealth) and the
rest as category `Alert`; *Settle* closes the period (`statement_settlements`): what's still off is booked as an `Alert`
expense or income (`source_id` `bankcheck:<account>:…`, recomputed when the same period is settled again; other months'
stay) and lines/entries up to that date are set aside, not listed. *Reopen* (`unsettle`) undoes the last one.
Vehicle GPS legs are built from consecutive points (Overland stores a drive as one-point segments); bump `routes.READER`
when the leg builder changes so every day is re-read (also on API startup).
Vehicles (`domains/vehicles/`, `/vehicles/*`, `/explore/vehicles` — an Explore sub-tab next to Movement): costs are ordinary Transportation expenses —
`transactions.vehicle_id`, or for history the vehicle's `subcategories`. Routes: GPS legs at vehicle speed
(`vehicle_legs`, read for every tagged day + every day of the last 45) are assigned by your pick
(`vehicle_leg_picks`, 0 = not mine) else the one vehicle whose day tag (`motorcycle` = Scooter ride, `car_drive` =
Car drive) is on the day; untagged / both-tag drives wait in "Who drove this?" (picking on an untagged day tags the
day). The day map's leg popup also lists your vehicles (`GET /vehicles/on/{date}`; a pick with `end` is a stretch —
whatever GPS touches it becomes that vehicle's drive, even if it read as walking). Odometer km between two readings go to the days used (tag or assigned legs), weighted by GPS km.
Reminders (`vehicle_reminders`, `reminders.py`): every N months / N km / a date → one open Plan task each
(daybook.db `tasks`, area `vehicles`); ticking it off in Plan starts the next cycle on sync. Nightly steps
`vehicle_routes`, `vehicle_reminders`.

## Activity days

An activity belongs to the **local** day where it started (Garmin `startTimeLocal`, Strava `start_date_local`),
never the GMT day — `domains/health/activity_dates.py`. `repair()` (API startup + after each Garmin sync) re-dates
stored rows, merges a workout recorded on two Garmin devices into the one from the device you usually use for that
sport (`activity_duplicates` keeps the dropped copy so a resync skips it), re-matches plan sessions on the changed
days (`domains/training/autolink.py`) and recomputes training load from there. Estimated ride power uses a per-ride
bike + luggage weight (`activity_gear`, default 10 kg; set per ride or per trip from the power card).

Renaming: the pencil next to an activity's title (`PATCH /activities/{id}` `{name}`, "" = back to Garmin's). Your name is kept in
`activity_names` (with the original) and written onto `activities.name`, so every page reads it as-is; a Garmin resync replaces
the whole row, so `repair()` re-applies it (`activity_names.reapply`).

Trainer-app rides without the watch (MyWhoosh …): `domains/health/trainer_import.py` makes a `source='trainer'`,
`indoor_cycling` activity from the .fit alone (`POST /activities/import-fit`, the Omyra **+ Add** sheet, also in the Log tab) or from
Intervals.icu (`--pull`, hourly `step trainer_pull`, + "Pull from Intervals.icu" → `POST /activities/import-intervals`:
rides not from Garmin/Strava, original file). If the watch recorded it too the file merges into the watch's
(`fit_import.attach`); a watch copy synced later absorbs it (`trainer_import.reconcile`, after the Garmin sync). Raw files
in `trainer_imports.raw_gz`. Autolink also fills a session ticked done by hand with no activity yet.

Prescribed steps everywhere (plan, day, activity, both pushes) are `workout_push.prescribed()` → `trimmed_structure` →
`domains/training/session_fit.fit`: the steps always sum to the day's minutes, by design — longer: a test's cool-down /
the session's own aerobic block grows, else the warm-up to 20' then an "Aerobic block" (Z2) after the set; shorter: aerobic
blocks, cool-down, warm-up, then as few reps as it takes. No generic filler. Sessions dated before 2026-12-09 keep the
old fill (`session_fit.legacy`, what the trainer was sent then). A template session is never shorter than its own steps
(mallorca_312 `_sess`); `session_fit.repair` (API startup) lengthens pending rows that are. `domains/health/workout_blocks.py` reads a trainer ride as steady blocks and lays those
steps on the recording (done / partial / skipped, power per step); Planned vs actual judges a structured session on its work steps.

Hand-placed sessions (`is_displaced`) stay put; the hourly reflow arranges the rest around them. Warnings (`_session_warnings`,
on `/goals/{id}/week` and the next 3 weeks of `/goals/{id}/sessions`): a pinned session longer than its day's window / on a
no-ride day / hard on an easy-only day, and a Z2 + VO2 ride whose set is off (its note names a well-spaced day held by a pinned
session). `plan_sessions.vo2_choice` (NULL = the plan decides, 'on' / 'off' = yours) — also for a pinned boost. A move / skip / take-on PATCH
re-plans at once. A set-aside session (no slot, gym/run swap) can be taken on: pending + pinned, note `gym_runs.NOTE_TAKEN`, never set
aside again. Taper depth: `race_goals.taper` (NULL = the plan's, 'light': 13–19 days out ×1.2, 6–12 ×1.35 — `domains/training/taper.py`,
applied in reflow's base_eff); the readiness card's projection (`plan_projection`) shows the other depth and switches it (`POST /goals/{id}/taper`).

Course rehearsals: a template session can name a route (`"route": stem` → `domains/training/plan_templates/routes/<stem>.gpx`).
`domains/training/plan_routes.sync()` (after every materialise + API startup, idempotent) gives the matching pending session
(week + type + role `long`) that GPX as its course — day-view map/climbs and a Coll course — keeping the plan's duration; after a
rebuild it re-attaches to the new rows and drops the orphans (template routes only, never a tour/race course).

Run zones (`domains/training/hr_zones.py`): % of run threshold HR — Z2 = 80–85 % (the research "zone 2", under the
aerobic threshold), or up to `athlete_zones.aerobic_hr` once a drift test measured it. Run benchmarks
(`domains/training/run_tests.py`, `POST /race-plans/benchmarks`): `run_race` (a 20–180 min race → threshold pace + HR,
scaled to 1 h) and `run_drift` (15' warm-up + 60' at one HR; Pa:HR drift ≤ 5 % → that HR is the AeT; read over the 60' after the warm-up, time-weighted by the watch's
timestamps — smart recording isn't evenly spaced); both read the session's run, else that day's. A `Test …` session is
always its own length: reflow's `base_eff` skips the volume factor and taper (`session_fit.tests_own_length` on startup). Never set the run threshold from 90 % of max HR when a test exists (optical spikes).
Palma Marathon (`plan_templates/palma_marathon.py`, 17 Oct 2027, sub-3:15): 25 weeks from the Monday after the 312;
MP steps use the fixed goal-pace token `{pace:s:277}` (b_race.GOAL_TOKEN), not the threshold-derived race pace.
The cockpit shows the nearest upcoming goal.

## Screen time (screenshots)

The iPhone gives a web app no Screen Time access, so each morning you add yesterday's Screen Time **Day view**
screenshots (top + Most Used list, up to 4, picked together). **Claude Haiku reads them** (`SCREEN_VISION_MODEL`) (`/screen-time/read`,
`domains/screen_time/vision.py`; the browser shrinks each to 1600 px first) and the draft shows that read's cost —
on-phone OCR was tried and dropped (it misread real screenshots). You check the draft, then `/screen-time/ingest`
saves it (a manual total only changes the total). Apps are productive / neutral / distracting (`screen_app_class`,
else `classes.BUILTIN`, else unsorted); an app and its website share `class_key` (`screenshot.py`). Time the
screenshots don't list (total − listed apps: deleted apps drop out of Screen Time) counts as **distracting**. Daybook's own web app (listed by the Pi's IP / `daybook-pi`) is left out of the day — iOS keeps
counting it while the phone is locked (`screenshot.without_daybook`; saved days repaired on startup). Each
day's split is stored on `screen_time` (`*_minutes`, re-split on API startup and when a class changes) — metrics
`screen_distracting` / `screen_productive`. Page: Health → Screen (`/health/screen`).

## Chess (road to 2000 rapid, 2027)

Spec + plan: `~/Desktop/chess/docs/SPEC.md`, `~/Desktop/chess/TRAINING_PLAN.md` (the prototype there is the reference
implementation until D3). Domain `domains/chess/`, router `/chess/*` (proxy `app/api/chess/[[...path]]`), own
**`chess.db`** (`infrastructure/db/chess_schema.sql`, created at API startup; `CHESS_DB` overrides the path). Nav home
between Omyra and Health (knight), Plan area `chess`, goal metric `chess_rapid`.
- **Sync**: `step chess_fetch` hourly (`domains/chess/sync.py`, stdlib — runs with plain `python3` on the Mac). A month is
  complete once read after it ended; the open month is asked with its ETag (304 = free). 10|0 is `time_control = '600'`,
  never `time_class` (pre-2020 10|0 was "blitz").
- **Derived on the Pi, never exported** (`derive.py`): `local_date` (that day's `days.timezone_offset`, else Madrid) and
  sessions (games ≤ 15 min apart: `session_pos`, `gap_s`, `loss_streak`).
- **Mac → Pi = JSONL rows, never a DB file** (`transfer.py`): `make chess-backfill` / `chess-export` / `chess-push`.
  Only `IMPORTABLE` tables travel; upsert only, nothing deleted, a row rewritten only if it differs (a second push reports
  0 changed). Pi-only tables (puzzle state/reviews/flags, reviews, gate_checks, logs, plan, reports) are refused by name.
  Keys are natural (url, (url, ply), text `run_key`) — never an autoincrement id shared between machines.
- **Pre-game check** (`gate.py`, `/chess/gate`): reads chess.com when opened; Play / Review first (last game lost, no
  one-line lesson in `reviews`) / Stop (tilted, 2 losses in a row today, today's games played — Mon–Fri 1, Sat 2, Sun 0 —
  or bored). Every check is kept with its reason and the game you then started (`played_url`). `GET /chess/gate/pass`
  answers the iPhone Shortcut ("go" for 3 min after a Play for training). Composure streak = days without a chain (a game
  straight after 2 losses in a row, or > 3 games in a day), from the plan's first day.
- **Engine (D2)** `domains/chess/analysis/`: Stockfish via python-chess (lazy import — the API boots without it), node-limited
  profiles in `engine.py` (METRICS 100k, PUZZLE 500k over every legal move, REVIEW 2M), keyed by `run_key`
  (`metrics·sf<ver>·100k`). Every position is searched on a **cleared hash** (Stockfish 19 ignores the node limit with a full
  hash — one endgame took 16 min) with a python watchdog that restarts the engine and retries once, else skips the position.
  Workers are threads with one engine each (a process pool hung at exit). `games.py` → `moves` + `game_metrics` (blunders,
  punish rate, missed mates, fast blunders, decisive blunder, rule flags). Bulk on the Mac: `make chess-analyse` (games since
  `CHESS_SINCE`, 4 workers, then puzzles) → `make chess-push`; the Pi only tops up: `step chess_analyse` (8 min) /
  `step chess_puzzles` (4 min), `nice -n 19`. Pi needs `apt install stockfish` + `pip install -r requirements.txt` (python-chess).
- **Puzzles (D3)** `domains/chess/puzzles/`: `build.py` turns my blunders into puzzles (kept only if ≤ 3 moves within 0.08 win
  chance of the best, the game move isn't one, and it cost ≥ 0.2), storing every legal move's score (`puzzles.analysis`) so
  the start position needs no engine. `schedule.py`: Leitner boxes (1, 3, 7, 14, 30, 90 days), 10 new a day (theme of the
  week first), at most 20 a day in all (due first; the rest waits — a day can always be finished; the trainer re-reads
  the queue on every visit, never a cached one), leeches (4 lapses) auto-flagged for Claude (`GET /chess/flags` → `PUT /chess/flags/{id}`). State is Pi-only;
  the prototype's progress imports once by (url, ply) (`puzzles/prototype.py`). Trainer `/chess/puzzles`
  (`components/chess/PuzzleTrainer.tsx`, chessground + chess.js): one attempt, hint, the "same move as in your game" warning,
  explanation facts with arrows (`explain.py`, ported), explore mode — positions past the start are scored by Stockfish WASM
  in the browser (`lib/stockfish.ts`, `public/stockfish/`, lite single-thread, GPL — COPYING.txt kept).
- **The day's checklist (D5)** `domains/chess/today.py`, `GET /chess/today`: "The daily hour" as items that tick
  themselves — Mon–Fri Lichess puzzles (15, theme of the week) · my puzzles (queue empty) · 1 game · a line on each loss;
  Sat 2 games, no tactics; Sun endgame drill + a look at the week (the only hand ticks, `chess_ticks`). My puzzles can't be
  judged afterwards, so each read stores what was left (`daily_log.puzzles_left`). Training streak = days fully done
  from PLAN_START. Shown on /chess and as a one-line Chess lane on Today (today only). The pre-game check says
  **Puzzles first** (verdict `train`) Mon–Fri until the Lichess puzzles are done.
- **Lichess (D6)** `domains/chess/sources/lichess.py`: `LICHESS_TOKEN` (scope puzzle:read) in the Pi's `.env` (not synced).
  `GET /api/puzzle/activity` → `lichess_puzzle_activity` (themes, local day) + puzzle rating → `rating_snapshots`;
  hourly `step chess_lichess` (also stores today's checklist), and pulled on opening /chess/today and the gate (≤ every 90 s).
  My Lichess **games** (rapid + classical, standard) → `lichess_games` on the same hourly step (`GET /api/games/user/<me>`,
  username from `/api/account`; not on the 90 s quick pull) — **only for puzzles**: `analysis/run.pending` and
  `puzzles/build.candidates` read them next to `games` (puzzle `source = 'lichess'`). Never into `games`: rating, plan, gate,
  checklist, progress and Wrapped stay chess.com only (they all join `games`). They are also listed in "Your games" on /chess (tagged Lichess, `recent_games(lichess=True)`) and open
  in the game review (`review.find` falls back to `lichess_games`; prev/next stay on the same site; no lesson-first fold).
- **Pages**: tabs Today (`/chess`: rating vs the plan's path — Quarter / To 2000 —, the checklist, your games with Sync) ·
  Progress (`/chess/progress`: blunders/punish/clock against the checkpoint, the tick = where the plan expects you today;
  habits, one-more-game cost, chains, gate) · Puzzles. **Game review** `/chess/games/{chess.com id}` (`domains/chess/review.py`):
  replay, expected-score curve from the moves' cp_before/cp_after, key moments (red = played, green = better, `explain.why`),
  time per move, its puzzles. After a loss the engine stays folded until the lesson line is written (or skipped).
  **Analyse now** (`POST /chess/games/{id}/analyse`) runs `python -m domains.chess.analysis.job <url>` in its own process
  (never in the API), any time control, then that game's puzzles; status in `data/chess_jobs/*.json`, polled by the page.
- Still to come (SPEC §13): the weekly report, D6's health insights, D7 (Claude reviews). Engine bulk stays on the Mac.

## Bikes (Gear)

`domains/training/bikes.py`, `/gear/*` (proxy `app/api/gear/[...path]`), Omyra → **Gear** (before Fuel), a bike picker on every
ride's page. A ride's bike = your pick (`activity_bikes`, NULL bike = not mine; "every ride of this trip" too) else the bike
whose `used_from`…`used_to` covers the day — **narrowest window wins** (a rental beats the everyday bike, a new bike from its
first day beats the old one); indoor/virtual rides get none unless picked. Computed on every read, never stored. Seeded once
(`app_settings.bikes_seeded`): Megamo Jakar 30 ≤ 21 Aug 2025, Pinarello Razha from 22 Aug 2025, Taiwan Rental over the Taiwan
block/trip. A bike's `weight_kg` + 1.5 kg kit is the estimated power's bike weight unless the ride sets one (`activity_gear`).
Per bike: km/hours/climbing, speed overall / flat (< 8 m/km) / hilly (≥ 15 m/km), places (trip city, else the `location` life
period), longest ride, km per month. Wrapped: a "bikes" card; an event's rides-since follow the bike whose `used_from` is
within 30 days of it.

## Films & series

`shows` (`domains/shows/store.py`, `/shows/*`, page `/explore/shows`, Today's **+** → Film/Series, a "Watched" section on the
day). A title is watched over `date_started`…`date_watched` (end = the day you finished; a start only when it took more than one
day) and shows on every day of it. Ratings are stars 1–5 (the old 1–10 halved once, `app_settings.shows_stars`). "Watched with"
is your People (contact names, as on restaurants) → a person's page lists what you watched together. Posters need no key: a
series from TVmaze then Wikipedia, a film from its English Wikipedia infobox only (`"<title> film"` search) — looked up after a
save, and for titles never tried on API startup (1/s; a rate-limited try stays untried). Explore's **Collections** tab
(`/explore/databases`): restaurants, books, flights, films & series.

## Steps & Wrapped

Steps: `domains/health/steps.py`, `GET /health/steps` → `/health/steps` (a drill-down from the Steps card in Health →
Overview, not a tab): this week / month / year / 365 days against the same stretch before, 52 weeks, 24 months, each year,
bests, the 10k streak. Finished days with a reading only (no zero days).

Wrapped (`domains/insights/wrapped.py`, `/wrapped`, `/wrapped/{key}`): story cards for an *occasion* = a named window —
`year:2026`, `birthday:34` (birthday to birthday), `decade:2020`, `age:30` (your 30s), `event:<life_events id>` (once a
year has passed). Windows with < 30 recorded days are left out. Cards are computed, no AI (steps, sport, sleep, mood,
habits, people, travel incl. first-time countries, flying, books/restaurants/songs, milestones, chess from chess.db, best
day), each compared with the window of the same length before; a card only appears when it has data. Tags count only
from `TAGS_SINCE` (2026 — not tracked properly before), and never a tag with `tags.wrapped_hidden = 1` (toggled in Plan → Habits:
the eye on each tag in Explore, or the habit's detail). An **event's** Wrapped is about the event, not the year between:
the day (its activity, where, who with, weather, mood, photo) + for `life_events.wrapped` = cycling/running the rides/runs
since. `wrapped` NULL = auto (a `loss` is hidden, a bike word → cycling, else the day); `hide` keeps it out of every
Wrapped (milestones too). Cards are posters in their own colour (`lib/wrapped-theme.ts`, shared by screen and PNG). Today shows one line
when one is *fresh* (`pick_fresh`: a year 20 Dec–14 Jan, the others for 14 days after they end). Share = the card as a
1080×1920 PNG from `app/api/wrapped/card` (`next/og`, Geist TTFs in `assets/fonts` (OFL), no emoji — the Pi
can't fetch twemoji offline; the day's photo is embedded from the API).

## Key Directories

- `infrastructure/web/` — Next.js frontend
- `infrastructure/api/` — FastAPI backend
- `infrastructure/db/` — SQLite schema + migrations
- `domains/` — domain logic (Garmin sync, locations, money, etc.)
- `data/photos/` — uploaded day photos (excluded from rsync, lives on Pi)

## iOS + Web Parity Rules

The Pi API is the single contract. Both the web app (`infrastructure/web/`) and the iOS app (`~/Desktop/daybook-ios/`) are thin clients of the same API. Changes must be kept in sync across both:

**When changing the Pi API (adding/renaming a field, new endpoint):**
1. Update `infrastructure/api/models/*.py` (Pydantic model)
2. Update `infrastructure/web/lib/api.ts` (TypeScript type)
3. Update the matching Swift struct in `daybook-ios/Daybook/DaybookApp/Models/*.swift`

**When changing a write operation (PATCH/POST body):**
- `DayPatch` exists in both `lib/api.ts` and `DayModels.swift` — update both
- Swift `DayPatch` uses explicit `CodingKeys` with snake_case strings — add the key there too
- Any new field on `DaySubjective` (read) also needs to appear in `DayPatch` (write) if it's user-editable, and in `QuestionnaireView` to be writable from iOS

**Known type mappings (API → Swift):**
- `list[str]` → `[String]?` (e.g. `companions`, `cities`)
- `list[SomeModel]` → `[SomeModel]?` where Swift struct matches Pydantic fields
- Snake_case API fields → camelCase Swift properties via `keyDecodingStrategy: .convertFromSnakeCase`
- Exception: structs with explicit `CodingKeys` enums bypass the strategy — all keys must be listed manually

**The data flow is always:** iOS app → PATCH/POST → Pi API → SQLite → GET → web app (and vice versa). There is no direct iOS↔web communication. A mood logged on iOS is immediately visible on the web because both read the same DB row.

**Push always the written code into github**
