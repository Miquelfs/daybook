// Chess (domains/chess on the Pi, its own chess.db). Reads go straight to the API; writes through
// the /api/chess proxy (no CORS).
const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type ChessResult = "win" | "loss" | "draw";

export type ChessGame = {
  url: string; local_date: string | null; start_utc: string | null; time_class: string | null;
  time_control: string | null; rated: number; my_color: "white" | "black"; my_rating: number | null;
  opp_rating: number | null; opp_name: string | null; result: ChessResult; how: string | null;
  opening: string | null; n_moves: number | null; my_clock_end: number | null; duration_s: number | null;
  session_pos: number | null; loss_streak: number | null;
};

export type ChainRow = { key: "first" | "after_win" | "after_1_loss" | "after_2_losses"; games: number; score: number | null };

export type ChessSummary = {
  account: string;
  rating: {
    rapid: number | null; best: number | null; as_of: string | null; delta_7d: number | null;
    next: { date: string; rating: number } | null; start: number;
  };
  series: { date: string; rating: number }[];
  milestones: { date: string; rating: number }[];
  ten_30d: { games: number; score: number | null };
  clock_in_losses: { median_s: number | null; games: number };
  minutes_this_week: number;
  fast_games_this_week: number;
  chains: {
    since: string | null; rows: ChainRow[]; sessions: number; long_sessions: number;
    long_session_change: number | null; short_session_change: number | null; longest: number;
  };
  composure: { current: number; best: number; last_break: string | null; why: string | null; since: string };
  screen_swap: {
    distracting_now: number | null; days_now: number; distracting_before: number | null; days_before: number;
    chess_per_day: number;
  } | null;
  theme: { key: string; label: string; url: string };
  process: ChessProcess;
  by_session: (ProcessAgg & { key: string; label: string })[];
  puzzles: PuzzleStats | null;
  games_total: number;
  games_ten: number;
  recent: ChessGame[];
};

// D2 — process metrics from the engine (blunders/game etc.), last 30 analysed 10|0 games vs the 30 before.
export type ProcessAgg = {
  games: number; blunders?: number; mistakes?: number; punish?: number | null; missed_mates?: number;
  fast_blunders?: number; decisive_losses?: number | null;
};
export type Checkpoint = { date: string; rating: number; blunders: number; clock: number; punish: number };
export type ChessProcess = {
  recent: ProcessAgg; before: ProcessAgg; series: (ProcessAgg & { week: string })[];
  flags: Record<string, number>; target: Checkpoint; analysed: number; backlog: number;
};

// D3 — puzzles from my own games.
export type Shape = { orig: string; dest?: string; brush: string };
export type Fact = { t: string; shapes: Shape[] };
export type PuzzleKind = "hung_material" | "missed_punish" | "missed_mate" | "other";
export type ScoredMove = { uci: string; san: string; cp: number; mate: number | null; pv: string[] };
export type Puzzle = {
  id: number; url: string; ply: number; move_no: number | null; fen: string; last_move_uci: string | null;
  my_color: "white" | "black"; played_san: string; played_uci: string; played_cp: number | null; best_cp: number | null;
  accepted: string[]; solution: string[]; refutation: string | null; kind: PuzzleKind; themes: string[];
  phase: string | null; game_date: string | null; box: number | null; lapses: number; due: string | null;
  analysis: ScoredMove[] | null; repeats: number; leech: boolean;
  flag: { question: string | null; explanation: string | null; explained_at: string | null } | null;
  why: { position: Fact[]; best: Fact[]; played: Fact[] };
};
export type PuzzleStats = {
  total: number; seen: number; mastered: number; due: number; new_today: number; leeches: number;
  week_reviews: number; week_correct: number; week_repeated_game_move: number; done_today: number;
};
export type AnswerResult = { box: number; due: string; lapses: number; leech: boolean; repeated_game_move: boolean };

export type GateVerdict = "play" | "review" | "train" | "stop";

// D5 — the day's checklist, ticked by the data (domains/chess/today.py).
export type ChecklistItem = {
  key: "lichess" | "puzzles" | "games" | "lessons" | "endgame" | "week";
  label: string; done: boolean; detail: string; href?: string; external?: boolean; manual?: boolean; over?: boolean;
  missing?: { url: string; opp_name: string | null }[];
};
export type ChessToday = {
  date: string; theme: { key: string; label: string; url: string }; items: ChecklistItem[]; done: boolean; count: number;
  streak: { current: number; best: number; days: number; done: number; missed: string[] };
  connected: boolean;
};
export type GateReason = "training" | "bored" | "tilted";

export type GateCheck = {
  id: number; asked_at: string; reason: GateReason | null; verdict: GateVerdict; why: string;
  played_url: string | null; offline?: boolean;
  state: {
    today: string; games_today: number; budget: number; losses_in_row: number; fast_today: number;
    tactics: { n: number; target: number; on_theme: number; minutes: number; done: boolean } | null;
    theme: { key: string; label: string; url: string };
    last: {
      url: string; result: ChessResult; how: string | null; opp_name: string | null; opp_rating: number | null;
      my_rating: number | null; opening: string | null; local_date: string | null; minutes_ago: number;
      lesson: string | null;
    } | null;
  };
};

export type GateStats = {
  checks: number; stops: number; played_after_stop: number;
  by_reason: Record<GateReason, { checks: number; played: number; won: number }>;
};

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}/chess${path}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

async function send<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/chess${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data?.detail === "string" ? data.detail : `HTTP ${res.status}`);
  return data as T;
}

export const chessApi = {
  summary: () => get<ChessSummary>("/summary"),
  games: (limit = 50, offset = 0, ten = false) => get<ChessGame[]>(`/games?limit=${limit}&offset=${offset}&ten=${ten ? 1 : 0}`),
  gateStats: () => get<GateStats>("/gate/stats"),
  openGate: () => send<GateCheck>("/gate"),
  setReason: (id: number, reason: GateReason) => send<GateCheck>(`/gate/${id}/reason`, { reason }),
  saveLesson: (url: string, lesson: string) => send<{ ok: boolean }>("/reviews", { url, lesson }),
  today: () => get<ChessToday>("/today"),
  tick: (item: string, done: boolean) => send<ChessToday>("/today/tick", { item, done }),
  puzzleQueue: () => get<Puzzle[]>("/puzzles/queue"),
  puzzleStats: () => get<PuzzleStats>("/puzzles/stats"),
  answer: (id: number, body: { correct: boolean; hint: boolean; answer_uci: string | null; seconds: number; device: string }) =>
    send<AnswerResult>(`/puzzles/${id}/answer`, body),
  flag: (id: number, question: string) => send<NonNullable<Puzzle["flag"]>>(`/puzzles/${id}/flag`, { question }),
  why: (fen: string, uci: string, line: string[]) =>
    get<Fact[]>(`/why?fen=${encodeURIComponent(fen)}&uci=${uci}&line=${line.join(",")}`),
};

/** 365 → "6:05" */
export function clock(s: number | null | undefined): string {
  if (s == null) return "—";
  const m = Math.floor(s / 60);
  return `${m}:${String(Math.round(s % 60)).padStart(2, "0")}`;
}

export function pct(x: number | null | undefined): string {
  return x == null ? "—" : `${Math.round(x * 100)}%`;
}

export const RESULT_MARK: Record<ChessResult, string> = { win: "1–0", loss: "0–1", draw: "½" };
