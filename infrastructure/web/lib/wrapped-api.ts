// Wrapped — story cards for a year, a birthday year, a decade or the year after a life event.
// Read straight from the Pi (GET only); the share PNG is rendered by app/api/wrapped/card.

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type WrappedKind = "year" | "birthday" | "decade" | "age" | "event";

export type Occasion = {
  key: string; kind: WrappedKind; title: string; sub: string;
  start: string; end: string; so_far: boolean; fresh?: boolean;
  mode?: "day" | "cycling" | "running"; event_id?: number;
};

export type WrappedItem = { label: string; value: string; href?: string };

export type WrappedCard = {
  id: string; eyebrow: string; value: string; unit: string; line: string;
  sub: string | null; items: WrappedItem[]; href: string | null;
  /** "/photos/…" on the Pi — the day's photo or the event's. */
  photo: string | null;
};

export type Wrapped = Occasion & { cards: WrappedCard[] };

async function get<T>(path: string): Promise<T> {
  const r = await fetch(`${BASE}${path}`);
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

export const photoSrc = (p: string) => `${BASE}${p}`;

export const wrappedApi = {
  list: () => get<{ occasions: Occasion[]; fresh: Occasion | null }>("/wrapped"),
  one: (key: string) => get<Wrapped>(`/wrapped/${encodeURIComponent(key)}`),
  /** The share image of one card (1080 × 1920 PNG), same origin. */
  cardUrl: (key: string, i: number) => `/api/wrapped/card?key=${encodeURIComponent(key)}&i=${i}`,
};
