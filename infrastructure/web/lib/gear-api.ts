// Gear — bikes and which bike each ride was on (/gear/* on the Pi; writes through app/api/gear).

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const BIKE_KINDS = ["road", "gravel", "mtb", "tt", "city", "rental", "other"] as const;
export type BikeKind = (typeof BIKE_KINDS)[number];

export type Bike = {
  id: number; name: string; kind: BikeKind; brand: string | null; model: string | null; year: number | null;
  weight_kg: number | null; frame_size: string | null; groupset: string | null; tyres: string | null;
  color: string | null; used_from: string | null; used_to: string | null; notes: string | null; retired: number;
};

export type BikeStats = Bike & {
  rides: number; km: number; hours: number; climb_m: number;
  speed: number | null; speed_flat: number | null; speed_hilly: number | null; flat_rides: number; hilly_rides: number;
  avg_hr: number | null; first: string | null; last: string | null;
  places: { name: string; km: number }[];
  longest: { id: string; date: string; name: string | null; km: number } | null;
  months: { month: string; km: number }[];
  picked: number;
};

export type GearOverview = { bikes: BikeStats[]; unassigned: { rides: number; indoor: number }; kit_kg: number };

export type BikeRide = { id: string; date: string; name: string | null; type: string; km: number; climb_m: number;
  speed: number | null; picked: boolean; where: string };

export type RideBike = { bike: Bike | null; picked: boolean; bikes: Pick<Bike, "id" | "name" | "kind" | "color" | "retired" | "weight_kg">[] };

async function send<T>(path: string, method: string, body?: unknown): Promise<T> {
  const r = await fetch(`/api/gear/${path}`, {
    method, headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (r.status === 204) return undefined as T;
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || `${method} ${path}: ${r.status}`);
  return d;
}

export const gearApi = {
  overview: (): Promise<GearOverview> => fetch(`${BASE}/gear/bikes`).then((r) => r.json()),
  rides: (bikeId: number): Promise<BikeRide[]> => fetch(`${BASE}/gear/bikes/${bikeId}/rides`).then((r) => r.json()),
  rideBike: (activityId: string): Promise<RideBike> =>
    fetch(`${BASE}/gear/rides/${encodeURIComponent(activityId)}`).then((r) => (r.ok ? r.json() : null)),
  add: (b: Partial<Bike>) => send<Bike>("bikes", "POST", b),
  edit: (id: number, b: Partial<Bike>) => send<Bike>(`bikes/${id}`, "PATCH", b),
  remove: (id: number) => send<void>(`bikes/${id}`, "DELETE"),
  pick: (activityId: string, body: { bike_id?: number | null; auto?: boolean; scope?: "ride" | "trip" }) =>
    send<RideBike & { activity_ids: string[]; trip: string | null }>(`rides/${encodeURIComponent(activityId)}`, "PUT", body),
};

export const bikeColor = (b: Pick<Bike, "color">) => b.color || "var(--viz-alt)";
