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
  games_total: number;
  games_ten: number;
  recent: ChessGame[];
};

export type GateVerdict = "play" | "review" | "stop";
export type GateReason = "training" | "bored" | "tilted";

export type GateCheck = {
  id: number; asked_at: string; reason: GateReason | null; verdict: GateVerdict; why: string;
  played_url: string | null; offline?: boolean;
  state: {
    today: string; games_today: number; budget: number; losses_in_row: number; fast_today: number;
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
