# Daybook — orchestration
# All targets run from the daybook/ root directory.
# Usage: make <target>

SHELL := /bin/bash
ROOT  := $(shell pwd)
VENV  := $(ROOT)/.venv
PY    := $(VENV)/bin/python
WEB   := $(ROOT)/infrastructure/web

.PHONY: setup db-init money-db-init sync-garmin sync-garmin-full sync-strava sync-strava-full strava-auth import-tracks geocode-tracks aviation-init import-full-csv import-aerolink api web dev prod kill cron-install cron-remove verify backup backup-cron-install backup-pull backup-pull-install backup-pull-remove storage-report clean-pyc deploy deploy-api deploy-deps _ship-code _health test help coll-device chess-backfill chess-analyse chess-export chess-push

PI_HOST ?= pi@daybook-pi
PI_DIR  ?= ~/daybook

# ── Bootstrap ─────────────────────────────────────────────────────────────────

setup:
	@echo "==> Setting up Daybook..."
	@if [ ! -f .env ]; then \
		cp .env.example .env; \
		echo "    Created .env from .env.example — fill in credentials if needed"; \
	else \
		echo "    .env already exists, skipping"; \
	fi
	@if [ ! -d $(VENV) ]; then \
		python3 -m venv $(VENV); \
		echo "    Created .venv"; \
	fi
	$(VENV)/bin/pip install -q -r requirements.txt
	@echo "    Python deps installed"
	cd $(WEB) && npm install --silent
	@echo "    npm deps installed"
	@echo "==> Setup complete. Run: make db-init"

# ── Database ──────────────────────────────────────────────────────────────────

db-init:
	@echo "==> Initialising database..."
	cd $(ROOT)/infrastructure/db && $(PY) init_db.py
	$(PY) -m infrastructure.db.backfill_days --start-date 2010-01-01
	@echo "==> Database ready"

money-db-init:
	@echo "==> Initialising money.db..."
	$(PY) -m domains.money.money_db
	@echo "==> money.db ready."

# ── Sync ──────────────────────────────────────────────────────────────────────

sync-garmin:
	@echo "==> Syncing Garmin (yesterday → today)..."
	$(PY) -m domains.health.garmin.garmin_sync
	@echo "==> Garmin sync done"

sync-garmin-full:
	@echo "==> Syncing Garmin full history (this takes a while)..."
	$(PY) -m domains.health.garmin.garmin_sync --full-history
	@echo "==> Full Garmin sync done"

sync-strava:
	@echo "==> Syncing Strava enrichment (last 30 days)..."
	$(PY) -m domains.health.strava.strava_sync --days 30
	@echo "==> Strava sync done"

sync-strava-full:
	@echo "==> Syncing Strava enrichment (full history, slow)..."
	$(PY) -m domains.health.strava.strava_sync --full-history
	@echo "==> Full Strava sync done"

aviation-init:
	@echo "==> Creating aviation tables and seeding airports..."
	$(PY) -m infrastructure.db.migrate_aviation
	@echo "==> Aviation DB ready. Run: make import-full-csv import-aerolink"

import-full-csv:
	@echo "==> Importing Full.csv (previous airline flights)..."
	$(PY) -m domains.aviation.importers.full_csv_importer
	@echo "==> Full.csv import done"

import-aerolink:
	@echo "==> Importing Aerolink.xls (training + early career)..."
	$(PY) -m domains.aviation.importers.aerolink_importer
	@echo "==> Aerolink import done"

strava-auth:
	@echo "==> Strava OAuth setup"
	@echo "    1. Open this URL in your browser:"
	@$(PY) -c "import os; from dotenv import load_dotenv; load_dotenv(); cid=os.getenv('STRAVA_CLIENT_ID',''); redirect=os.getenv('STRAVA_REDIRECT_URI','http://localhost:8000/strava/callback'); print(f'   https://www.strava.com/oauth/authorize?client_id={cid}&redirect_uri={redirect}&response_type=code&approval_prompt=auto&scope=activity:read_all')"
	@echo "    2. Authorize the app."
	@echo "    3. You will be redirected to http://localhost:8000/strava/callback?code=XXXX"
	@echo "       The API server handles token exchange automatically."
	@echo "    4. Run: make sync-strava"

# ── Location import ───────────────────────────────────────────────────────────

import-tracks:
	@echo "==> Importing GPS tracks (no geocode, fast)..."
	$(PY) -m domains.locations.import_tracks --no-geocode "$(JSON)"
	@echo "==> Done. Run: make geocode-tracks"

geocode-tracks:
	@echo "==> Geocoding tracks via Nominatim (1 req/sec — run overnight for full history)..."
	$(PY) -m domains.locations.geocode_tracks $(LIMIT)
	@echo "==> Geocoding done"

# ── Servers ───────────────────────────────────────────────────────────────────

api:
	@echo "==> Starting FastAPI on http://0.0.0.0:8000 ..."
	@exec $(VENV)/bin/uvicorn infrastructure.api.main:app \
		--host 0.0.0.0 --port 8000 --reload \
		--reload-dir infrastructure/api \
		--reload-dir domains \
		--reload-dir infrastructure/db

web:
	@echo "==> Starting Next.js on http://localhost:3000 ..."
	cd $(WEB) && npm run dev

dev:
	@echo "==> Starting API + Web..."
	@$(MAKE) kill 2>/dev/null; true
	@$(PY) -m infrastructure.db.backfill_days --start-date 2010-01-01 2>/dev/null
	@$(VENV)/bin/uvicorn infrastructure.api.main:app \
		--host 0.0.0.0 --port 8000 --reload \
		--reload-dir infrastructure/api \
		--reload-dir domains \
		--reload-dir infrastructure/db & \
	API_PID=$$!; \
	echo "    API pid=$$API_PID — waiting for it to accept connections..."; \
	for i in 1 2 3 4 5 6 7 8 9 10; do \
		sleep 1; \
		curl -sf http://127.0.0.1:8000/ >/dev/null 2>&1 && break; \
		echo "    waiting... ($$i/10)"; \
	done; \
	echo "    API ready."; \
	cd $(WEB) && npm run dev & WEB_PID=$$!; \
	cd $(ROOT); \
	echo "    Web pid=$$WEB_PID"; \
	echo ""; \
	echo "  API → http://127.0.0.1:8000"; \
	echo "  Web → http://localhost:3000"; \
	echo ""; \
	echo "  Ctrl-C to stop both."; \
	trap "echo ''; echo 'Stopping...'; kill $$API_PID $$WEB_PID 2>/dev/null; wait $$API_PID $$WEB_PID 2>/dev/null; true" INT TERM; \
	wait

prod:
	@echo "==> Starting production API + Web (no reload, 1 worker)..."
	@$(MAKE) kill 2>/dev/null; true
	@$(VENV)/bin/uvicorn infrastructure.api.main:app \
		--host 0.0.0.0 --port 8000 --workers 1 & \
	API_PID=$$!; \
	echo "    API pid=$$API_PID — waiting for it to accept connections..."; \
	for i in 1 2 3 4 5 6 7 8 9 10; do \
		sleep 1; \
		curl -sf http://127.0.0.1:8000/ >/dev/null 2>&1 && break; \
		echo "    waiting... ($$i/10)"; \
	done; \
	echo "    API ready."; \
	cd $(WEB) && npm start & WEB_PID=$$!; \
	cd $(ROOT); \
	echo "    Web pid=$$WEB_PID"; \
	echo ""; \
	echo "  API → http://0.0.0.0:8000"; \
	echo "  Web → http://0.0.0.0:3000"; \
	echo ""; \
	echo "  Ctrl-C to stop both."; \
	trap "echo ''; echo 'Stopping...'; kill $$API_PID $$WEB_PID 2>/dev/null; wait $$API_PID $$WEB_PID 2>/dev/null; true" INT TERM; \
	wait

kill:
	@echo "==> Killing any processes on ports 8000 and 3000..."
	@fuser -k 8000/tcp 2>/dev/null; true
	@fuser -k 3000/tcp 2>/dev/null; true
	@echo "    Done"

cron-install:
	@echo "==> Installing daily sync cron job..."
	@chmod +x $(ROOT)/infrastructure/scripts/daily_sync.sh
	@CRON_LINE="0 * * * * cd $(ROOT) && $(ROOT)/infrastructure/scripts/daily_sync.sh >> $(ROOT)/infrastructure/scripts/logs/cron.log 2>&1"; \
	( crontab -l 2>/dev/null | grep -v "daily_sync.sh"; echo "$$CRON_LINE" ) | crontab -
	@echo "    Cron job installed: runs daily_sync.sh every hour"
	@echo "    View with: crontab -l"
	@echo "    Logs at:   infrastructure/scripts/logs/"

cron-remove:
	@echo "==> Removing daily sync cron job..."
	@( crontab -l 2>/dev/null | grep -v "daily_sync.sh" ) | crontab -
	@echo "    Done"

# ── Quality ───────────────────────────────────────────────────────────────────

verify:
	@echo "==> Running coverage reports..."
	@echo ""
	@echo "── Garmin ──────────────────────────────"
	$(PY) -m domains.health.garmin.garmin_verify
	@echo ""
	@echo "── Sync log (last 10) ──────────────────"
	$(PY) infrastructure/scripts/sync_log_tail.py

# ── Backup ────────────────────────────────────────────────────────────────────

backup:
	@bash $(ROOT)/infrastructure/scripts/backup.sh

# Run on the Pi: nightly DB snapshot at 03:30 (replaces any existing backup.sh cron line).
backup-cron-install:
	@CRON_LINE="30 3 * * * cd $(ROOT) && $(ROOT)/infrastructure/scripts/backup.sh >> $(ROOT)/infrastructure/scripts/logs/backup.log 2>&1"; \
	( crontab -l 2>/dev/null | grep -v "backup.sh"; echo "$$CRON_LINE" ) | crontab -
	@echo "    Backup cron installed: 03:30 daily → data/backups/ (keeps 3)"

# Run on the Mac: pull the Pi's snapshots into ~/Backups/daybook (keeps history).
PULL_LABEL  := com.daybook.pull-backups
PULL_SCRIPT := $(HOME)/.local/share/daybook/pull_backups.sh
PULL_PLIST  := $(HOME)/Library/LaunchAgents/$(PULL_LABEL).plist
PULL_LOG    := $(HOME)/Library/Logs/daybook-backup-pull.log

backup-pull:
	@bash $(ROOT)/infrastructure/scripts/pull_backups.sh

# launchd can't run scripts from ~/Desktop (macOS privacy protection), so the
# script is copied to ~/.local/share/daybook. Re-run after editing pull_backups.sh.
# Runs daily at 10:00; if the Mac was asleep, launchd runs it on wake.
backup-pull-install:
	@mkdir -p $(dir $(PULL_SCRIPT)) $(HOME)/Library/LaunchAgents $(HOME)/Library/Logs
	@install -m 755 $(ROOT)/infrastructure/scripts/pull_backups.sh $(PULL_SCRIPT)
	@printf '%s\n' \
		'<?xml version="1.0" encoding="UTF-8"?>' \
		'<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">' \
		'<plist version="1.0"><dict>' \
		'  <key>Label</key><string>$(PULL_LABEL)</string>' \
		'  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$(PULL_SCRIPT)</string></array>' \
		'  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>10</integer><key>Minute</key><integer>0</integer></dict>' \
		'  <key>StandardOutPath</key><string>$(PULL_LOG)</string>' \
		'  <key>StandardErrorPath</key><string>$(PULL_LOG)</string>' \
		'</dict></plist>' > $(PULL_PLIST)
	@launchctl bootout gui/$$(id -u)/$(PULL_LABEL) 2>/dev/null || true
	@launchctl bootstrap gui/$$(id -u) $(PULL_PLIST)
	@echo "    Installed $(PULL_LABEL): daily 10:00 → ~/Backups/daybook"
	@echo "    Log: $(PULL_LOG)"
	@echo "    Run now: launchctl kickstart gui/$$(id -u)/$(PULL_LABEL)"

backup-pull-remove:
	@launchctl bootout gui/$$(id -u)/$(PULL_LABEL) 2>/dev/null || true
	@rm -f $(PULL_PLIST) $(PULL_SCRIPT)
	@echo "    Removed $(PULL_LABEL) (pulled backups in ~/Backups/daybook are kept)"

# Run on the Pi: disk usage + measured daily growth + days until the SD card is full.
storage-report:
	@python3 $(ROOT)/infrastructure/scripts/storage_report.py

# ── Deploy to Pi ──────────────────────────────────────────────────────────────

# ── Deploy (build on the Mac, never on the Pi) ──────────────────────────────
# The Pi (1 CPU, ~1 GB) cannot run `next build` — it OOM-thrashes until it needs
# a power-cycle. So: build here, ship code + the prebuilt .next, restart, then
# health-check. One SSH connection is reused for every step (ControlMaster), so
# even without key auth there is a single password prompt.
#   make deploy        full deploy (frontend + backend)
#   make deploy-api    backend/scripts only (no build, restarts the API)
#   make deploy-deps   once, when web dependencies change (npm install on the Pi)
SSH_OPTS := -o ControlMaster=auto -o ControlPath=$(HOME)/.ssh/cm-daybook-%r@%h:%p -o ControlPersist=180
SSH      := ssh $(SSH_OPTS)
RSYNC_EXCLUDES := --exclude='.git' --exclude='.next' --exclude='node_modules' --exclude='__pycache__' \
	--exclude='*.pyc' --exclude='.venv' --exclude='data/' --exclude='infrastructure/db/*.db' \
	--exclude='infrastructure/db/*.db-wal' --exclude='infrastructure/db/*.db-shm' \
	--exclude='infrastructure/scripts/logs/' --exclude='nohup.out' --exclude='.env' \
	--exclude='infrastructure/docker/'

deploy:
	@echo "==> [1/5] Building frontend on the Mac (type-checked) ..."
	cd $(WEB) && npm run build
	@$(MAKE) --no-print-directory _ship-code
	@echo "==> [3/5] Shipping prebuilt .next ..."
	rsync -az --partial --delete --timeout=120 -e "$(SSH)" $(WEB)/.next/ $(PI_HOST):$(PI_DIR)/infrastructure/web/.next/
	@echo "==> [4/5] Restarting services ..."
	$(SSH) $(PI_HOST) "sudo systemctl restart daybook-api daybook-web"
	@$(MAKE) --no-print-directory _health

deploy-api:
	@$(MAKE) --no-print-directory _ship-code
	@echo "==> Restarting API ..."
	$(SSH) $(PI_HOST) "sudo systemctl restart daybook-api"
	@$(MAKE) --no-print-directory _health

deploy-deps:
	$(SSH) $(PI_HOST) "cd $(PI_DIR)/infrastructure/web && npm install --omit=dev"

_ship-code:
	@echo "==> [2/5] Syncing code + web env to $(PI_HOST) ..."
	@# Drop the Pi's __pycache__ dirs (outside .venv/node_modules) first: they're excluded
	@# from the sync, so a module deleted on the Mac would otherwise leave a dir rsync
	@# "cannot delete". Python regenerates them on the next import.
	$(SSH) $(PI_HOST) "cd $(PI_DIR) && find . -path ./.venv -prune -o -path ./infrastructure/web/node_modules -prune -o -type d -name __pycache__ -prune -exec rm -rf {} +"
	rsync -a --delete $(RSYNC_EXCLUDES) -e "$(SSH)" $(ROOT)/ $(PI_HOST):$(PI_DIR)/
	rsync -a -e "$(SSH)" $(WEB)/.env.local $(PI_HOST):$(PI_DIR)/infrastructure/web/.env.local

_health:
	@echo "==> [5/5] Health check ..."
	@ok=0; for i in $$(seq 1 40); do \
	  if $(SSH) $(PI_HOST) "curl -fsS -m 5 -o /dev/null http://localhost:8000/system/status && curl -fsS -m 15 -o /dev/null http://localhost:3000/" 2>/dev/null; then ok=1; break; fi; \
	  sleep 3; \
	done; \
	if [ $$ok -ne 1 ]; then echo "!! Services did not come back — check: ssh $(PI_HOST) 'journalctl -u daybook-api -u daybook-web -n 50'"; exit 1; fi; \
	$(SSH) $(PI_HOST) "curl -fsS -m 10 http://localhost:8000/system/status" | python3 -c 'import json,sys; d=json.load(sys.stdin); print("    API + web up. System status:", d["overall"].upper()); [print("    -", c["level"], c["label"], "—", c["detail"]) for c in d["checks"] if c["level"]!="ok"]'
	@echo "==> Deploy complete → http://daybook-pi:3000"


# ── Tests ─────────────────────────────────────────────────────────────────────
# Stdlib unittest — runs on the Mac (no venv needed) and on the Pi. Router-level
# tests that need FastAPI skip themselves when it isn't installed.
test:
	python3 -m unittest discover -s tests -t . -v

# ── Chess ─────────────────────────────────────────────────────────────────────
# Heavy chess work runs on the Mac and reaches the Pi as rows, never as a DB file (the Pi is the
# source of truth). The Mac's own chess.db is infrastructure/db/chess.db (never synced — *.db).
#   make chess-backfill   every chess.com month again, into the Mac's chess.db (stdlib python3)
#   make chess-analyse    Stockfish over rated 10|0 games since CHESS_SINCE, then puzzles (4 engines; needs
#                         `python3 -m pip install --user chess` once + Homebrew stockfish). Re-runnable: only what's missing.
#   make chess-export     JSONL per importable table → data/chess_export/ (+ the prototype trainer's progress)
#   make chess-push       export, copy to the Pi, upsert there (deploy the code first; re-running changes nothing)
CHESS_EXPORT := $(ROOT)/data/chess_export
CHESS_SINCE  ?= 2024-01-01
CHESS_PROTO  ?= $(HOME)/Desktop/chess/data/games.db

chess-backfill:
	python3 -m domains.chess.sync --full

chess-analyse:
	python3 -m domains.chess.analysis.run --workers 4 --all --since $(CHESS_SINCE)
	python3 -m domains.chess.puzzles.build --workers 4 --all

chess-export:
	rm -rf $(CHESS_EXPORT)
	python3 -m domains.chess.transfer export --out $(CHESS_EXPORT)
	@if [ -f "$(CHESS_PROTO)" ]; then python3 -m domains.chess.puzzles.prototype export "$(CHESS_PROTO)" $(CHESS_EXPORT)/progress.json; fi

chess-push: chess-export
	$(SSH) $(PI_HOST) "mkdir -p $(PI_DIR)/data/chess_import && rm -f $(PI_DIR)/data/chess_import/*.jsonl $(PI_DIR)/data/chess_import/progress.json"
	rsync -az --partial --timeout=120 -e "$(SSH)" $(CHESS_EXPORT)/ $(PI_HOST):$(PI_DIR)/data/chess_import/
	$(SSH) $(PI_HOST) "cd $(PI_DIR) && .venv/bin/python -m domains.chess.transfer import data/chess_import && if [ -f data/chess_import/progress.json ]; then .venv/bin/python -m domains.chess.puzzles.prototype import data/chess_import/progress.json; fi"

# ── Coll ──────────────────────────────────────────────────────────────────────
# Pretend to be Coll against the Pi: sync, download + check packs, upload rides
# (domains/coll/device.py). The token is read from the Pi's .env.
#   make coll-device RIDES=~/Desktop/ciclocomputer/sim/out
COLL_URL ?= http://daybook-pi:8000
coll-device:
	@COLL_TOKEN=$$(ssh $(PI_HOST) "grep '^COLL_TOKEN=' $(PI_DIR)/.env | cut -d= -f2-"); \
	[ -n "$$COLL_TOKEN" ] || { echo "no COLL_TOKEN in the Pi's .env"; exit 1; }; \
	COLL_TOKEN=$$COLL_TOKEN python3 -m domains.coll.device --url $(COLL_URL) $(RIDES)

# ── Housekeeping ──────────────────────────────────────────────────────────────

clean-pyc:
	@echo "==> Removing __pycache__ folders..."
	find $(ROOT) -type d -name __pycache__ \
		-not -path "$(VENV)/*" \
		-not -path "$(WEB)/node_modules/*" \
		-exec rm -rf {} + 2>/dev/null; true
	@echo "==> Done"

# ── Help ──────────────────────────────────────────────────────────────────────

help:
	@echo ""
	@echo "Daybook — available targets:"
	@echo ""
	@echo "  make setup             Create .env, install Python + npm deps"
	@echo "  make db-init           Create daybook.db and backfill days spine"
	@echo "  make sync-garmin       Pull yesterday + today from Garmin Connect"
	@echo "  make sync-garmin-full  Pull full Garmin history (first run only)"
	@echo "  make money-db-init     Create money.db and seed budgets"
	@echo "  make strava-auth       Print Strava OAuth URL for first-time setup"
	@echo "  make sync-strava       Pull last 30 days of Strava enrichment"
	@echo "  make sync-strava-full  Pull full Strava history (first run only)"
	@echo "  make aviation-init     Create aviation tables and seed airports (first run only)"
	@echo "  make import-full-csv   Import Full.csv from previous airline"
	@echo "  make import-aerolink   Import Aerolink.xls (training + early career)"
	@echo "  make cron-install      Install hourly cron job (Garmin sync)"
	@echo "  make cron-remove       Remove the hourly sync cron job"
	@echo "  make import-tracks     Import a location-history JSON: make import-tracks JSON=path/to/file.json"
	@echo "  make geocode-tracks    Geocode un-geocoded tracks (Nominatim, 1 req/sec)"
	@echo "  make api               Start FastAPI dev server (port 8000)"
	@echo "  make web               Start Next.js dev server (port 3000)"
	@echo "  make dev               Start both servers (waits for API before web)"
	@echo "  make prod              Start production servers (no --reload, Pi-safe)"
	@echo "  make kill              Kill anything on ports 8000 and 3000"
	@echo "  make verify            Print coverage + gap report for all domains"
	@echo "  make backup            Snapshot databases to data/backups/"
	@echo "  make backup-cron-install  (Pi) Nightly 03:30 DB snapshot cron"
	@echo "  make backup-pull       (Mac) Pull Pi snapshots into ~/Backups/daybook now"
	@echo "  make backup-pull-install  (Mac) Schedule the pull daily via launchd"
	@echo "  make backup-pull-remove   (Mac) Remove the launchd pull job"
	@echo "  make storage-report    (Pi) Disk usage, growth rate, days until full"
	@echo "  make clean-pyc         Remove __pycache__ directories"
	@echo "  make deploy            Rsync code to Pi, build frontend, restart services"
	@echo ""
