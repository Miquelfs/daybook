const BASE =
  (typeof window === "undefined"
    ? process.env.API_INTERNAL_URL
    : undefined) ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://localhost:8000";

const PROXY_BASE = typeof window === "undefined" ? BASE : "";

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`${res.status} ${path}`);
  return res.json();
}

async function proxyPost<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${PROXY_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`POST ${path} failed ${res.status}`);
  return res.json();
}

async function proxyPatch<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${PROXY_BASE}${path}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`PATCH ${path} failed ${res.status}`);
  return res.json();
}

async function proxyDelete(path: string): Promise<void> {
  const res = await fetch(`${PROXY_BASE}${path}`, {
    method: "DELETE",
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`DELETE ${path} failed ${res.status}`);
}

// ── Types ─────────────────────────────────────────────────────────────────────

export interface Show {
  id: number;
  title: string;
  /** First day, when it took more than one (a film over two evenings, a series). */
  date_started: string | null;
  /** The day you finished it (or the only day). */
  date_watched: string | null;
  type: string | null;       // "movie" | "show" | "documentary"
  genre: string | null;
  platform: string | null;
  companions: string | null;
  rating_mf: number | null;   // stars 1–5
  rating_ad: number | null;   // stars 1–5
  notes: string | null;
  cover_url: string | null;
  created_at: string;
  updated_at: string;
}

export interface ShowIn {
  title: string;
  date_started?: string;
  date_watched?: string;
  type?: string;
  genre?: string;
  platform?: string;
  companions?: string;
  rating_mf?: number;
  rating_ad?: number;
  notes?: string;
}

export interface ShowStats {
  total: number;
  by_year: Record<string, number>;
  by_type: Record<string, number>;
  by_genre: Record<string, number>;
  by_platform: Record<string, number>;
  avg_rating_mf: number | null;
  top_rated: { id: number; title: string; type: string | null; rating_mf: number; cover_url: string | null }[];
}

// ── API ───────────────────────────────────────────────────────────────────────

export const showsApi = {
  stats: (year?: number | null): Promise<ShowStats> =>
    get(`/shows/stats${year ? `?year=${year}` : ""}`),

  list: (params?: { year?: number; date?: string; type?: string; genre?: string; platform?: string }): Promise<Show[]> => {
    const qs = new URLSearchParams();
    if (params?.date) qs.set("date", params.date);
    else if (params?.year) qs.set("year", String(params.year));
    if (params?.type) qs.set("type", params.type);
    if (params?.genre) qs.set("genre", params.genre);
    if (params?.platform) qs.set("platform", params.platform);
    const q = qs.toString();
    return get(`/shows${q ? `?${q}` : ""}`);
  },

  get: (id: number): Promise<Show> => get(`/shows/${id}`),

  create: (body: ShowIn): Promise<Show> => proxyPost("/api/shows", body),

  /** "" clears a field. */
  update: (id: number, body: Partial<Record<keyof ShowIn | "cover_url", string | number | null>>): Promise<Show> =>
    proxyPatch(`/api/shows/${id}`, body),

  /** Look the poster up again now. */
  refetchCover: (id: number): Promise<Show> => proxyPost(`/api/shows/${id}/cover`, {}),

  delete: (id: number): Promise<void> => proxyDelete(`/api/shows/${id}`),
};

/** "12 – 14 Mar" / "14 Mar 2026" — the days a title was watched over. */
export function watchedSpan(s: Pick<Show, "date_started" | "date_watched">, withYear = true): string | null {
  const fmt = (d: string, y: boolean) => {
    const dt = new Date(d + "T12:00:00");
    return dt.toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(y ? { year: "numeric" } : {}) });
  };
  const end = s.date_watched, start = s.date_started;
  if (!end && !start) return null;
  if (!end) return `since ${fmt(start!, withYear)}`;
  if (!start || start === end) return fmt(end, withYear);
  const sameMonth = start.slice(0, 7) === end.slice(0, 7);
  return `${sameMonth ? String(Number(start.slice(8))) : fmt(start, false)} – ${fmt(end, withYear)}`;
}

export const SHOW_TYPES = [
  { value: "movie", label: "Film" },
  { value: "show", label: "Series" },
  { value: "documentary", label: "Documentary" },
] as const;

export const SHOW_TYPE_LABEL: Record<string, string> = { movie: "Film", show: "Series", documentary: "Documentary" };
