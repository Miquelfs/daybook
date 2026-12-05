const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type ScreenClass = "productive" | "neutral" | "distracting";

export const CLASS_LABEL: Record<ScreenClass, string> = {
  productive: "Productive", neutral: "Neutral", distracting: "Distracting",
};

export type ScreenSplit = { productive: number; neutral: number; distracting: number; unsorted: number };

export type ScreenAppUsage = {
  bundle_id: string; app_name: string | null; minutes: number;
  kind: string | null; key: string | null; cls: ScreenClass | null;
};

export type ScreenTimeDay = {
  date: string;
  total_minutes: number | null;
  unlocks: number | null;
  notifications: number | null;
  source: string | null;
  top_app: string | null;
  top_app_name: string | null;
  top_app_minutes: number | null;
  split: ScreenSplit | null;
  app_usage: ScreenAppUsage[];
  categories: { name: string; minutes: number }[];
};

export type DraftApp = { id: string; name: string; kind: "app" | "site"; key: string; minutes: number; cls: ScreenClass | null };

export type ScreenDraft = {
  date: string;
  date_found: boolean;
  total_minutes: number | null;
  pickups: number | null;
  notifications: number | null;
  categories: { name: string; minutes: number }[];
  apps: DraftApp[];
  warnings: string[];
  source: "claude";
  existing: { total_minutes: number | null; source: string | null } | null;
  /** What this read cost (Claude's tokens at list price). */
  cost_usd?: number | null;
};

export type ScreenAvg = {
  days_logged: number; days_split: number;
  total: number | null; pickups: number | null;
  productive: number | null; neutral: number | null; distracting: number | null; unsorted: number | null;
  /** Part of distracting: time the screenshots didn't list (deleted apps). */
  unlisted: number | null;
};

export type ScreenReportApp = {
  key: string; name: string; also: string[]; cls: ScreenClass | null; picked: boolean;
  minutes: number; per_day: number; prev_per_day: number | null; days_used: number; last_date: string;
};

export type ScreenReport = {
  start: string; end: string;
  avg: ScreenAvg; prev: ScreenAvg;
  days: { date: string; total: number | null; pickups: number | null;
          productive: number | null; neutral: number | null; distracting: number | null; unsorted: number | null }[];
  apps: ScreenReportApp[];
  weeks: ({ week: string } & ScreenAvg)[];
  categories: { name: string; per_day: number }[];
};

export type ScreenAppEntry = {
  key: string; name: string; minutes_30d: number; days: number; last_date: string;
  cls: ScreenClass | null; picked: boolean; default: ScreenClass | null;
};

async function send<T>(path: string, method: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/screen-time${path}`, {
    method,
    headers: body instanceof FormData ? undefined : { "Content-Type": "application/json" },
    body: body instanceof FormData ? body : body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data?.detail === "string" ? data.detail : `HTTP ${res.status}`);
  return data as T;
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}/screen-time${path}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

/** Long edge to 1600 px, JPEG: Screen Time's text stays sharp and Claude bills the image at
 *  ~1.5k tokens instead of ~4k for a full-resolution screenshot. */
async function shrink(file: File, longEdge = 1600): Promise<Blob> {
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, longEdge / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, "image/jpeg", 0.9));
    return blob ?? file;
  } catch {
    return file;
  }
}

function localToday(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export const screenApi = {
  day: (date: string) => get<ScreenTimeDay>(`/${date}`),
  report: (days: number) => get<ScreenReport>(`/report?days=${days}`),
  apps: () => get<ScreenAppEntry[]>("/apps"),
  setClass: (key: string, cls: ScreenClass | null) =>
    send<{ key: string; cls: ScreenClass | null }>(`/apps/${encodeURIComponent(key)}`, "PUT", { cls }),
  readWithClaude: async (files: File[]) => {
    const fd = new FormData();
    for (const f of files) fd.append("files", await shrink(f), "screenshot.jpg");
    fd.append("today", localToday());
    return send<ScreenDraft>("/read", "POST", fd);
  },
  save: (body: {
    date: string; total_minutes: number; unlocks?: number | null; notifications?: number | null;
    source: "screenshot" | "manual"; categories?: { name: string; minutes: number }[];
    app_usage?: { name: string; minutes: number }[];
  }) => send<{ status: string }>("/ingest", "POST", body),
};

export function fmtMin(m: number | null | undefined): string {
  if (m == null) return "—";
  const r = Math.round(m);
  const h = Math.floor(r / 60);
  const min = r % 60;
  if (h === 0) return `${min}m`;
  return min > 0 ? `${h}h ${min}m` : `${h}h`;
}
