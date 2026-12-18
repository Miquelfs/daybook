-- chess.db — the chess domain (docs: ~/Desktop/chess/docs/SPEC.md §5, CLAUDE.md "Chess").
-- Idempotent: run at API startup by domains.chess.db.init_chess_db().
--
-- Two kinds of tables:
--   * imported from the Mac (domains/chess/transfer.py IMPORTABLE): games, accounts, analysis_runs,
--     moves, game_metrics, puzzles, puzzle_candidates_done — the same rows the Pi's nightly jobs write;
--   * Pi-only (never imported, never exported over): everything you do in the app — puzzle state,
--     reviews, flags, the pre-game check, logs, plan, reports.
-- Keys are natural (game url, (url, ply), run key text), never an autoincrement id shared between
-- machines: a run 1 on the Mac and a run 1 on the Pi would collide.

CREATE TABLE IF NOT EXISTS accounts (
    username    TEXT PRIMARY KEY,
    is_current  INTEGER NOT NULL DEFAULT 0,
    note        TEXT
);

-- One row per game from chess.com. Source columns come from the API / PGN; local_date, tz_source and
-- the session columns are derived on the Pi (domains/chess/derive.py) and never exported.
CREATE TABLE IF NOT EXISTS games (
    url           TEXT PRIMARY KEY,
    account       TEXT NOT NULL,
    end_time      INTEGER NOT NULL,     -- unix seconds (chess.com end_time)
    start_utc     TEXT,                 -- ISO UTC, from the PGN's UTCDate/UTCTime
    end_utc       TEXT,                 -- ISO UTC
    duration_s    INTEGER,              -- end − start (NULL for daily/correspondence games)
    time_class    TEXT,                 -- bullet / blitz / rapid / daily (chess.com's label — pre-2020 10|0 was "blitz")
    time_control  TEXT,                 -- "600", "600+5", "1/86400" — 10|0 is time_control = '600'
    rules         TEXT,                 -- chess / chess960 / ...
    rated         INTEGER,
    my_color      TEXT,                 -- white / black
    my_rating     INTEGER,              -- after the game
    opp_rating    INTEGER,
    opp_name      TEXT,
    result        TEXT,                 -- win / loss / draw
    how           TEXT,                 -- chess.com code for how it ended (resigned, checkmated, timeout, …)
    eco_url       TEXT,
    opening       TEXT,                 -- readable name from eco_url, move suffixes dropped
    n_moves       INTEGER,              -- full moves
    my_clock_end  REAL,                 -- seconds left on my clock after my last move
    opp_clock_end REAL,
    pgn           TEXT,
    fetched_at    TEXT,
    -- derived on the Pi
    local_date    TEXT,                 -- the game's day on your clock (days.timezone_offset, else Europe/Madrid)
    tz_source     TEXT,                 -- 'day' (that day's offset) | 'home'
    session_start TEXT,                 -- start_utc of the first game of its session (games ≤ 15 min apart)
    session_pos   INTEGER,              -- 1 = first game of the session
    gap_s         INTEGER,              -- seconds since the previous game ended (NULL = first ever)
    loss_streak   INTEGER               -- losses in a row in this session before this game
);
CREATE INDEX IF NOT EXISTS idx_chess_games_tc ON games(time_control, end_time);
CREATE INDEX IF NOT EXISTS idx_chess_games_day ON games(local_date);

-- Games from Lichess — only to make puzzles from (the engine + puzzle builder read them next to `games`).
-- Kept out of `games` on purpose: ratings, the plan, the pre-game check, the checklist, progress and the
-- Wrapped are chess.com only. Fetched on the Pi by the hourly chess_lichess step (domains/chess/sources/lichess.py).
CREATE TABLE IF NOT EXISTS lichess_games (
    url           TEXT PRIMARY KEY,     -- https://lichess.org/<id>
    account       TEXT NOT NULL,        -- my Lichess username
    end_time      INTEGER NOT NULL,     -- unix seconds (lastMoveAt)
    start_utc     TEXT,
    speed         TEXT,                 -- rapid / classical
    time_control  TEXT,                 -- "600", "600+5" (same shape as chess.com's)
    rated         INTEGER,
    my_color      TEXT,
    my_rating     INTEGER,
    opp_rating    INTEGER,
    opp_name      TEXT,
    result        TEXT,                 -- win / loss / draw
    how           TEXT,                 -- Lichess status (mate, resign, outoftime, draw, …)
    opening       TEXT,
    n_moves       INTEGER,
    my_clock_end  REAL,
    pgn           TEXT,
    local_date    TEXT,
    fetched_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_lichess_games_day ON lichess_games(local_date);

-- Which monthly archives are complete, and the ETag of the last read (a 304 costs nothing).
CREATE TABLE IF NOT EXISTS fetched_months (
    account    TEXT NOT NULL,
    month      TEXT NOT NULL,           -- YYYY/MM
    etag       TEXT,
    fetched_at TEXT,
    PRIMARY KEY (account, month)
);

-- chess.com /stats, once a day (the per-game rating history is games.my_rating).
CREATE TABLE IF NOT EXISTS rating_snapshots (
    date           TEXT PRIMARY KEY,
    rapid          INTEGER,
    blitz          INTEGER,
    bullet         INTEGER,
    daily          INTEGER,
    rapid_best     INTEGER,
    lichess_puzzle INTEGER
);

-- ── Analysis (D2) ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS analysis_runs (
    run_key        TEXT PRIMARY KEY,    -- e.g. 'metrics·sf19·300k·mac-20261215'
    profile        TEXT NOT NULL,       -- metrics / review / puzzle
    engine_version TEXT,
    nodes          INTEGER,
    multipv        INTEGER,
    started_at     TEXT,
    host           TEXT
);

CREATE TABLE IF NOT EXISTS moves (           -- one row per MY move
    url            TEXT NOT NULL,
    ply            INTEGER NOT NULL,
    run_key        TEXT NOT NULL,
    move_no        INTEGER,
    fen            TEXT,
    played_san     TEXT,
    played_uci     TEXT,
    best_uci       TEXT,
    best_line      TEXT,
    reply_line     TEXT,
    cp_before      INTEGER,
    cp_after       INTEGER,
    wc_loss        REAL,
    label          TEXT,                -- ok / inaccuracy / mistake / blunder
    phase          TEXT,
    clock_left     REAL,
    think_time     REAL,
    reply_captures INTEGER,
    opp_blundered  INTEGER,
    punished       INTEGER,
    PRIMARY KEY (url, ply, run_key)
);

CREATE TABLE IF NOT EXISTS game_metrics (
    url                  TEXT NOT NULL,
    run_key              TEXT NOT NULL,
    blunders             INTEGER,
    mistakes             INTEGER,
    inaccuracies         INTEGER,
    decisive_blunder_ply INTEGER,
    opp_blunders         INTEGER,
    punished             INTEGER,
    missed_mates         INTEGER,
    avg_think_mid        REAL,
    fast_blunders        INTEGER,
    rule_flags           TEXT,          -- JSON
    PRIMARY KEY (url, run_key)
);

CREATE TABLE IF NOT EXISTS eval_cache (
    fen        TEXT NOT NULL,
    profile    TEXT NOT NULL,
    result     TEXT,                    -- JSON: all moves with cp, mate, pv
    created_at TEXT,
    PRIMARY KEY (fen, profile)
);

-- ── Puzzles (D3) ───────────────────────────────────────────────────────────────
-- id is local to each machine; (url, ply) is the key between machines.
CREATE TABLE IF NOT EXISTS puzzles (
    id            INTEGER PRIMARY KEY,
    url           TEXT NOT NULL,
    ply           INTEGER NOT NULL,
    move_no       INTEGER,
    fen           TEXT,
    last_move_uci TEXT,
    my_color      TEXT,
    played_san    TEXT,
    played_uci    TEXT,
    played_cp     INTEGER,
    best_cp       INTEGER,
    accepted      TEXT,                 -- JSON uci[]
    solution      TEXT,                 -- JSON uci[]
    refutation    TEXT,                 -- SAN
    kind          TEXT,                 -- hung_material | missed_punish | missed_mate | other
    themes        TEXT,                 -- JSON
    phase         TEXT,
    game_date     TEXT,
    source        TEXT DEFAULT 'own',
    run_key       TEXT,
    created_at    TEXT,
    retired       INTEGER NOT NULL DEFAULT 0,
    -- analysis TEXT: every legal move at the start (JSON) — added by db.ALTERS
    UNIQUE (url, ply)
);

CREATE TABLE IF NOT EXISTS puzzle_candidates_done (
    url    TEXT NOT NULL,
    ply    INTEGER NOT NULL,
    kept   INTEGER,
    reason TEXT,
    PRIMARY KEY (url, ply)
);

-- ── Pi-only: what you do in the app ───────────────────────────────────────────
CREATE TABLE IF NOT EXISTS puzzle_state (
    puzzle_id     INTEGER PRIMARY KEY,
    box           INTEGER,
    due           TEXT,
    lapses        INTEGER NOT NULL DEFAULT 0,
    last_reviewed TEXT
);

CREATE TABLE IF NOT EXISTS puzzle_reviews (
    id                 INTEGER PRIMARY KEY,
    puzzle_id          INTEGER NOT NULL,
    reviewed_at        TEXT,
    correct            INTEGER,
    hint               INTEGER,
    answer_uci         TEXT,
    seconds            REAL,
    repeated_game_move INTEGER,
    device             TEXT
);

CREATE TABLE IF NOT EXISTS puzzle_flags (
    puzzle_id    INTEGER PRIMARY KEY,
    flagged_at   TEXT,
    question     TEXT,
    explanation  TEXT,
    explained_at TEXT,
    explained_by TEXT
);

CREATE TABLE IF NOT EXISTS reviews (
    url         TEXT PRIMARY KEY,
    lesson      TEXT,                   -- the one line written before the engine (review protocol step 1)
    my_notes    TEXT,
    review_md   TEXT,
    created_at  TEXT,
    model       TEXT,
    digest_hash TEXT
);

-- The pre-game check (D1b): every time you open it before playing — why, what it said, what you did.
CREATE TABLE IF NOT EXISTS gate_checks (
    id          INTEGER PRIMARY KEY,
    asked_at    TEXT NOT NULL,          -- ISO UTC
    local_date  TEXT NOT NULL,
    reason      TEXT,                   -- training / bored / tilted (NULL until tapped)
    verdict     TEXT NOT NULL,          -- play / review / stop
    why         TEXT,                   -- the line shown
    state       TEXT,                   -- JSON snapshot: games today, loss streak, last game, unreviewed…
    played_url  TEXT                    -- the next game started after this check (filled by derive)
);
CREATE INDEX IF NOT EXISTS idx_chess_gate_day ON gate_checks(local_date);

CREATE TABLE IF NOT EXISTS daily_log (
    date             TEXT PRIMARY KEY,
    tactics_min      INTEGER,
    personal_puzzles INTEGER,
    lichess_puzzles  INTEGER,
    games            INTEGER,
    reviews          INTEGER,
    endgame_min      INTEGER,
    book_min         INTEGER,
    note             TEXT,
    source           TEXT              -- auto | manual
);

CREATE TABLE IF NOT EXISTS lichess_puzzle_activity (
    id            TEXT PRIMARY KEY,
    date          TEXT,
    theme         TEXT,
    rating        INTEGER,
    win           INTEGER,
    puzzle_rating INTEGER
);
-- themes TEXT (JSON, the puzzle's Lichess themes) and local_date TEXT are added by db.ALTERS.
-- daily_log.puzzles_left (my puzzles still in today's queue, last seen that day) likewise.

-- What the day's checklist can't see (Sunday's endgame drill, the weekly look): ticked by hand.
CREATE TABLE IF NOT EXISTS chess_ticks (
    local_date TEXT NOT NULL,
    item       TEXT NOT NULL,
    at         TEXT,
    PRIMARY KEY (local_date, item)
);

CREATE TABLE IF NOT EXISTS plan_quarters (
    id               INTEGER PRIMARY KEY,
    name             TEXT,
    start            TEXT,
    end              TEXT,
    rating_target    INTEGER,
    blunders_target  REAL,
    clock_target_min REAL,
    punish_target    REAL,
    book             TEXT,
    notes            TEXT
);

CREATE TABLE IF NOT EXISTS plan_weeks (
    week_start TEXT PRIMARY KEY,
    quarter_id INTEGER,
    themes     TEXT,                    -- JSON lichess themes
    practice   TEXT,
    focus      TEXT,
    chosen_by  TEXT                     -- plan | auto
);

CREATE TABLE IF NOT EXISTS weekly_reports (
    week_start   TEXT PRIMARY KEY,
    metrics      TEXT,                  -- JSON
    narrative_md TEXT,
    created_at   TEXT
);
