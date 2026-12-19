// On the server: API_INTERNAL_URL (localhost) takes precedence.
// On the client: NEXT_PUBLIC_API_URL is baked in at build time.
const BASE =
  (typeof window === "undefined"
    ? process.env.API_INTERNAL_URL
    : undefined) ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://localhost:8000";

// Mutations use the Next.js proxy to avoid browser CORS issues.
const PROXY_BASE = typeof window === "undefined" ? BASE : "";

export type SleepData = {
  duration_seconds: number | null;
  deep_seconds: number | null;
  light_seconds: number | null;
  rem_seconds: number | null;
  awake_seconds: number | null;
  avg_hrv: number | null;
  avg_spo2: number | null;
  score: number | null;
};

export type DailyStats = {
  steps: number | null;
  active_calories: number | null;
  total_calories: number | null;
  resting_hr: number | null;
  stress_avg: number | null;
  body_battery_low: number | null;
  body_battery_high: number | null;
};

export type HRVData = {
  last_night_avg: number | null;
  weekly_avg: number | null;
  status: string | null;
};

export type Activity = {
  id: string;
  date: string;
  source: string;
  strava_id: string | null;
  activity_type: string | null;
  name: string | null;
  start_time: string | null;
  duration_seconds: number | null;
  distance_meters: number | null;
  elevation_gain_meters: number | null;
  avg_heart_rate: number | null;
  max_heart_rate: number | null;
  calories: number | null;
  has_polyline: boolean;
  /** Encoded route — present on the day payload so the day view can map it. */
  polyline?: string | null;
  user_notes: string | null;
  user_rating: number | null;
};

export type ActivityStreams = {
  distance: number[];
  time: number[];
  heartrate: number[] | null;
  altitude: number[] | null;
  velocity: number[] | null;
  cadence: number[] | null;
  hr_zones: { z1: number; z2: number; z3: number; z4: number; z5: number } | null;
  available: string[];
};

export type ActivityComputedMetrics = {
  normalized_power_w: number | null;
  intensity_factor: number | null;
  variability_index: number | null;
  efficiency_factor: number | null;
  decoupling_pct: number | null;
  relative_effort: number | null;
  hr_tss: number | null;
  zones_json: string | null;
  garmin_aerobic_te: number | null;
  garmin_anaerobic_te: number | null;
  garmin_activity_load: number | null;
};

export type ActivitySplit = {
  split_index: number;
  type: string | null;
  distance_m: number | null;
  time_s: number | null;
  avg_pace_s_per_km: number | null;
  gap_s_per_km: number | null;
  avg_hr: number | null;
  avg_power_w: number | null;
  avg_cadence: number | null;
  elev_gain_m: number | null;
  avg_grade: number | null;
};

export type TennisPlayer = {
  contact_id: number;
  name: string;
  emoji: string | null;
  role: "partner" | "opponent" | "coach";
};

export type TennisSession = {
  session_type: "match" | "training";
  format: "singles" | "doubles" | null;
  result: "win" | "loss" | "draw" | null;
  score: string | null;
  surface: "hard" | "clay" | "grass" | "indoor" | null;
  focus: string | null;
  coaching_notes: string | null;
  players: TennisPlayer[];
};

export type TennisSessionWrite = {
  session_type: "match" | "training";
  format?: string | null;
  result?: string | null;
  score?: string | null;
  surface?: string | null;
  focus?: string | null;
  coaching_notes?: string | null;
  partner_ids: number[];
  opponent_ids: number[];
  coach_ids: number[];
};

export type PlanSessionStep = {
  kind: "steady" | "intervals" | "swim_set";
  label: string;
  zone?: string;
  work_zone?: string;
  rest_zone?: string;
  duration_min?: number;
  reps?: number;
  work_min?: number;
  rest_min?: number;
  distance_m?: number;
  rest_s?: number;
  cue?: string;
};

/** A planned route (GPX) a session follows — tour days. `polyline`/`profile` only on the day view. */
export type PlanCourse = {
  name: string; km: number; climb_m: number; climb_raw_m: number; high_m: number | null; minutes: number;
  avg_kmh: number | null; tss: number;
  climbs: { km: number; length_km: number; gain_m: number; avg_pct: number; max_200m_pct: number; start_min: number; minutes: number }[];
  tunnels: { from_km: number; to_km: number; length_km: number; peak_m: number }[];
  polyline?: string; profile?: [number, number][];
  descent_m?: number | null;
  start?: [number, number];
  /** Where the day sits in its tour. */
  stage?: { n: number; of: number; block: string; total_km: number; share_pct: number } | null;
  /** Sunrise / sunset at the start, local time, on the day it's ridden. */
  daylight?: { sunrise: string; sunset: string } | null;
};

export type LinkedPlanSession = {
  id: number;
  goal_id: number;
  session_type: string;
  discipline: string;
  intensity_zone: string;
  duration_min: number;
  effective_duration_min: number | null;
  week_number: number;
  structure: PlanSessionStep[] | null;
  fueling: Record<string, unknown> | null;
  rpe_actual?: number | null;
  /** Tour day: the planned course, and how much of it the ride followed. */
  course?: (Pick<PlanCourse, "name" | "km" | "climb_m" | "climb_raw_m" | "high_m" | "minutes" | "tss" | "tunnels">
            & { followed_pct: number | null }) | null;
};

// Real activity stats merged onto a plan session that was completed by (auto- or
// manually) linking the activity logged that day. Present when a session has a
// completed_activity_id.
export type SessionActual = {
  activity_id: string;
  name: string | null;
  activity_type: string | null;
  distance_m: number | null;
  moving_time_s: number | null;
  duration_s: number | null;
  avg_hr: number | null;
  max_hr: number | null;
  avg_speed_mps: number | null;
  tss: number | null;
};

export type FuelingLog = {
  carbs_g: number | null;
  fluids_ml: number | null;
  sodium_mg: number | null;
  gi_severity: number | null;
  gi_notes: string | null;
};

export type ActivityDetail = Activity & {
  /** The name it came with (Garmin's), when you renamed it; PATCH {name: ""} goes back to it. */
  renamed_from?: string | null;
  /** JSON; for a Coll ride: {source: "coll", ride_id, course: {id, name, how} | null, …} */
  raw_payload?: string | null;
  moving_time_seconds: number | null;
  avg_speed_mps: number | null;
  avg_power_watts: number | null;
  training_stress_score: number | null;
  start_lat: number | null;
  start_lng: number | null;
  polyline: string | null;
  segment_efforts: SegmentEffort[];
  computed: ActivityComputedMetrics | null;
  splits: ActivitySplit[];
  tennis: TennisSession | null;
  plan_session: LinkedPlanSession | null;
  fueling_log: FuelingLog | null;
  fit_import?: FitImport | null;
};

/** A trainer-app .fit file merged into a watch activity (power, cadence, speed, distance). */
export type FitImport = {
  filename: string | null;
  device: string | null;
  imported_at: string;
  offset_s: number;
  align_method: "hr" | "clock" | "start";
  align_corr: number | null;
  clock_skew_s: number | null;
  channels: string[];
  ftp_w: number | null;
  threshold_hr: number | null;
  seconds?: number;
  covered_s?: number;
  distance_m?: number | null;
  avg_power_w?: number | null;
  max_power_w?: number | null;
  avg_cadence?: number | null;
  ascent_m?: number | null;
  best_20min?: { start_s: number; avg_power_w: number; avg_hr: number | null } | null;
  hr_source?: "file" | "watch";
};

export type SegmentEffort = {
  id: number;
  segment_name: string;
  segment_distance_meters: number | null;
  segment_type: string | null;
  duration_seconds: number;
  avg_heart_rate: number | null;
  avg_power_watts: number | null;
  is_personal_record: boolean;
};

export type SyncStatus = {
  source: string;
  last_attempt_at: string;
  last_success_at: string | null;
  last_error: string | null;
  records_synced: number;
};

export type LocationVisit = {
  start_time: string;
  end_time: string;
  semantic_type: string | null;
  place_name: string | null;
  city: string | null;
  country: string | null;
  lat: number | null;
  lng: number | null;
};

export type DayTagSummary = {
  tag_id: number;
  slug: string;
  name: string;
  icon: string | null;
  category: string;
  color: string | null;
  note: string | null;
};

export type DaySubjective = {
  energy: number | null;
  mood: number | null;
  stress: number | null;
  sleep_quality: number | null;
  notes: string | null;
  daily_question: string | null;
  daily_answer: string | null;
  tags: string | null;
  mood_note: string | null;
  duty_day: boolean;
  away_from_base: boolean;
  timezone_offset: number | null;
  gratitude: string | null;
  intention: string | null;
  learning: string | null;
  focus_score: number | null;
  error_log: string | null;
  photo_caption: string | null;
};

export type WeatherData = {
  condition: string | null;
  temp_min: number | null;
  temp_max: number | null;
  temp_mean: number | null;
  precipitation: number | null;
  weather_code: number | null;
  wind_speed_max: number | null;
};

export type LoadIndexData = {
  fatigue_score: number | null;
  hrv_load: number | null;
  sleep_debt: number | null;
  tss_load: number | null;
  timezone_penalty: number | null;
  recovery_status: string | null;
};

export type DayDetail = {
  date: string;
  subjective: DaySubjective;
  sleep: SleepData | null;
  daily_stats: DailyStats | null;
  hrv: HRVData | null;
  activities: Activity[];
  location: { cities: string[]; total_distance_meters: number } | null;
  visits: LocationVisit[];
  companions: string[];
  photo_url: string | null;
  tags: DayTagSummary[];
  weather: WeatherData | null;
  load_index: LoadIndexData | null;
};

export type Contact = {
  id: number;
  name: string;
  emoji: string | null;
  group_: string | null;
  /** 'YYYY-MM-DD', or '--MM-DD' when the year is unknown. */
  birthday?: string | null;
};

export type DaySummary = {
  date: string;
  energy: number | null;
  mood: number | null;
  stress: number | null;
  sleep_duration_seconds: number | null;
  steps: number | null;
  resting_hr: number | null;
  hrv_last_night: number | null;
  activity_count: number;
  flight_count: number;
  passenger_flight_count: number;
  cities: string[];
  duty_day: boolean;
  away_from_base: boolean;
  daily_question: string | null;
  daily_answer: string | null;
  photo_path: string | null;
  photo_caption: string | null;
  tags: string | null;
  tags_list: string[];
};

export type CoreQuestion = {
  id: string;
  text: string;
  type: "scale" | "boolean" | "text";
  field: string;
  tag?: string;
  hint?: string;
};

export type Questionnaire = {
  date: string;
  core: CoreQuestion[];
  rotating: { id: string; text: string; type: string; field: string };
};

export type DayPatch = Partial<{
  energy: number;
  mood: number;
  stress: number;
  sleep_quality: number;
  notes: string;
  daily_question: string;
  daily_answer: string;
  tags: string;
  mood_note: string;
  duty_day: boolean;
  away_from_base: boolean;
  gratitude: string;
  intention: string;
  learning: string;
  focus_score: number;
  error_log: string;
  photo_caption: string;
}>;

// ─── Aviation types ───────────────────────────────────────────────────────────

export type FlightSummary = {
  id: string;
  date: string;
  source: string;
  dep_icao: string | null;
  arr_icao: string | null;
  dep_iata: string | null;
  arr_iata: string | null;
  flight_number: string | null;
  aircraft_reg: string | null;
  aircraft_type: string | null;
  operator: string | null;
  crew_role: string | null;
  pic_name: string | null;
  off_block_utc: string | null;
  on_block_utc: string | null;
  block_seconds: number | null;
  airborne_seconds: number | null;
  pic_seconds: number;
  sic_seconds: number;
  night_seconds: number;
  distance_nm: number | null;
  takeoffs_day: number;
  takeoffs_night: number;
  landings_day: number;
  landings_night: number;
  is_sim: boolean;
  landing_rating: number | null;
};

export type AirportInfo = {
  icao: string;
  iata: string | null;
  name: string | null;
  city: string | null;
  country: string | null;
  latitude: number | null;
  longitude: number | null;
};

export type FlightDetail = FlightSummary & {
  takeoff_utc: string | null;
  landing_utc: string | null;
  takeoff_crew: string | null;
  landing_crew: string | null;
  sim_type: string | null;
  ifr_seconds: number;
  pax_total: number | null;
  pax_adult: number | null;
  pax_child: number | null;
  pax_infant: number | null;
  freight_kg: number | null;
  baggage_kg: number | null;
  fuel_block_kg: number | null;
  fuel_trip_kg: number | null;
  fuel_reserves_kg: number | null;
  fuel_uplift_kg: number | null;
  fuel_burn_kg: number | null;
  fuel_burn_diff_kg: number | null;
  delay_minutes: number | null;
  delay_code: string | null;
  delay_reason: string | null;
  notes: string | null;
  remarks: string | null;
  dep_airport: AirportInfo | null;
  arr_airport: AirportInfo | null;
};

export type LogbookTotals = {
  block_hours: number;
  pic_hours: number;
  sic_hours: number;
  night_hours: number;
  ifr_hours: number;
  sim_hours: number;
  sim_sessions: number;
  distance_nm: number;
  sectors: number;
  takeoffs_day: number;
  takeoffs_night: number;
  landings_day: number;
  landings_night: number;
};

export type LogbookStats = {
  totals: LogbookTotals;
  by_year: { year: string; sectors: number; block_hours: number; pic_hours: number; sic_hours: number; night_hours: number; takeoffs: number; landings: number }[];
  by_month: { month: string; sectors: number; block_hours: number }[];
  by_role: { role: string; sectors: number; block_hours: number }[];
  by_aircraft_type: { aircraft_type: string; sectors: number; block_hours: number }[];
  airports_visited: number;
  countries_visited: number;
};

export type RouteFrequency = {
  dep_icao: string;
  arr_icao: string;
  dep_iata: string | null;
  arr_iata: string | null;
  dep_lat: number | null;
  dep_lon: number | null;
  arr_lat: number | null;
  arr_lon: number | null;
  count: number;
  total_block_hours: number;
  operator: string | null;
  source: string | null;
};

export type AirportVisit = {
  icao: string;
  iata: string | null;
  name: string | null;
  city: string | null;
  country: string | null;
  latitude: number | null;
  longitude: number | null;
  visit_count: number;
  first_visit: string | null;
  last_visit: string | null;
};

export type CurrencyStatus = {
  reference_date: string;
  takeoffs_landings_90d: number;
  takeoffs_90d: number;
  landings_90d: number;
  night_takeoffs_90d: number;
  night_landings_90d: number;
  next_expiry_date: string | null;
  night_current: boolean;
  night_expiry_date: string | null;
};

export type LimitWindow = {
  label: string;
  hours: number;
  limit_hours: number;
  window_start: string;
  window_end: string;
};

export type FlightTimeLimits = {
  reference_date: string;
  days_28: LimitWindow;
  calendar_year: LimitWindow;
  months_12: LimitWindow;
};

export type NightCalcResult = {
  night_seconds: number;
  duration_seconds: number;
  night_takeoff: boolean;
  night_landing: boolean;
};

export type PilotLicense = {
  id: number;
  category: string;   // licence | rating | medical | training | other
  name: string;
  number: string | null;
  issued_date: string | null;
  valid_until: string | null;
  remarks: string | null;
};

export type PilotLicenseIn = {
  category: string;
  name: string;
  number?: string | null;
  issued_date?: string | null;
  valid_until?: string | null;
  remarks?: string | null;
};

type AnalyticFlight = { id: string; date: string; dep_icao: string | null; arr_icao: string | null; dep_iata: string | null; arr_iata: string | null; block_seconds: number; dep_city: string | null; arr_city: string | null };

export type FlightAnalytics = {
  longest_flight: AnalyticFlight | null;
  shortest_flight: AnalyticFlight | null;
  top_route: { dep_icao: string; arr_icao: string; dep_iata: string | null; arr_iata: string | null; cnt: number; total_hours: number } | null;
  top_airport: { icao: string; iata: string | null; city: string | null; country: string | null; visits: number } | null;
  busiest_month: { month: string; sectors: number; block_hours: number } | null;
  year_over_year: { year: string; sectors: number; block_hours: number; pic_hours: number; night_hours: number }[];
  countries: string[];
  top_destinations: { arr_icao: string; arr_iata: string | null; city: string | null; country: string | null; visits: number }[];
  aircraft_breakdown: { aircraft_type: string; sectors: number; block_hours: number }[];
  avg_sector_by_year: { year: string; avg_block_hours: number }[];
  top_registrations: { aircraft_reg: string; aircraft_type: string | null; sectors: number; block_hours: number }[];
  fuel_stats: { avg_burn_kg: number; total_burn_kg: number; avg_uplift_kg: number; flights_with_fuel: number } | null;
  burn_by_type: { aircraft_type: string; avg_burn_kg: number; kg_per_nm: number | null; flights: number }[];
  pax_stats: { avg_pax: number; total_pax: number; max_pax: number; flights_with_pax: number } | null;
  night_stats: {
    night_hours: number;
    block_hours: number;
    night_takeoffs: number;
    night_landings: number;
    night_sectors: number;
    full_night_sectors: number;
    night_pct: number;
    darkest_month: { month: string; night_hours: number; night_sectors: number } | null;
    most_night_flight: (AnalyticFlight & { night_seconds: number }) | null;
  } | null;
  operators: { op_label: string; sectors: number; block_hours: number }[];
  delay_stats: { delayed_flights: number; avg_delay_min: number; max_delay_min: number; total_delay_min: number } | null;
  delay_by_code: { delay_code: string; cnt: number; avg_min: number }[];
};

export type PunctualityGroup = {
  flights: number;
  avg_delay_min: number | null;
  on_time_pct: number | null;
};

export type FlightPunctuality = {
  available: boolean;
  total_flights: number;
  on_time_pct?: number;
  avg_delay_min?: number;
  median_delay_min?: number;
  distribution?: { on_time: number; "16_30": number; "31_60": number; over_60: number };
  top_causes?: { code: string; reason: string | null; count: number; avg_min: number }[];
  by_departure_hour?: { hour: number; flights: number; avg_delay_min: number; on_time_pct: number }[];
  earlies_vs_lates?: { split_hour_utc: number; earlies: PunctualityGroup; lates: PunctualityGroup };
  worst_routes?: { route: string; flights: number; avg_delay_min: number }[];
  by_month?: { month: string; flights: number; avg_delay_min: number }[];
};

export type FlightIn = {
  date: string;
  dep_icao?: string;
  arr_icao?: string;
  dep_iata?: string;
  arr_iata?: string;
  flight_number?: string;
  aircraft_reg?: string;
  aircraft_type?: string;
  operator?: string;
  crew_role?: string;
  off_block_utc?: string;
  on_block_utc?: string;
  takeoff_utc?: string;
  landing_utc?: string;
  block_seconds?: number;
  airborne_seconds?: number;
  is_sim?: boolean;
  sim_type?: string;
  pic_name?: string;
  takeoffs_day?: number;
  takeoffs_night?: number;
  landings_day?: number;
  landings_night?: number;
  night_seconds?: number;
  notes?: string;
  pax_total?: number;
  pax_adult?: number;
  pax_child?: number;
  pax_infant?: number;
  freight_kg?: number;
  baggage_kg?: number;
  fuel_uplift_kg?: number;
  fuel_block_kg?: number;
  fuel_burn_kg?: number;
  delay_minutes?: number;
  delay_code?: string;
  delay_reason?: string;
};

// ─── Life in Weeks types ──────────────────────────────────────────────────────

export type LifeEventType = "career" | "relationship" | "travel" | "loss" | "achievement" | "other";

export type LifeProfile = {
  birthdate: string;
  display_name: string | null;
  created_at: string;
  updated_at: string;
};

export type LifePeriod = {
  id: number;
  label: string;
  category: string;
  layer: string;
  color: string;
  start_date: string;
  end_date: string | null;
  notes: string | null;
  sort_order: number;
  created_at: string;
  updated_at: string;
};

export type LifePeriodIn = {
  label: string;
  category: string;
  layer?: string;
  color: string;
  start_date: string;
  end_date?: string | null;
  notes?: string | null;
  sort_order?: number;
};

export type AutoCappedPeriod = {
  id: number;
  label: string;
  old_end_date: string | null;
  new_end_date: string;
};

export type LifePeriodCreateResponse = {
  period: LifePeriod;
  auto_capped: AutoCappedPeriod[];
};

export type LifeEvent = {
  id: number;
  event_date: string;
  label: string;
  type: LifeEventType;
  notes: string | null;
  photo_url: string | null;
  /** What its Wrapped shows: null = auto (a loss hidden, a bike → rides since, else the day). */
  wrapped: LifeEventWrapped | null;
  created_at: string;
  updated_at: string;
};

export type LifeEventWrapped = "hide" | "day" | "cycling" | "running";

export type LifeEventIn = {
  event_date: string;
  label: string;
  type: LifeEventType;
  notes?: string | null;
  wrapped?: LifeEventWrapped | "auto";
};

export type LifeWeekCell = {
  row: number;
  col: number;
  week_start: string;
  week_end: string;
  is_past: boolean;
  is_current: boolean;
  periods: LifePeriod[];
  events: LifeEvent[];
};

/** One grid row — birthday to birthday — in numbers (GET /life/year/{age}). */
export type LifeYear = {
  age: number;
  start: string;
  end: string;
  state: "past" | "now" | "ahead";
  mood?: { days: number; avg: number; energy: number | null };
  trips?: { count: number; nights: number; countries: string[];
            list: { start: string; end: string; name: string | null; nights: number;
                    named?: boolean; cities?: string[]; countries?: string[] }[] };
  sport?: { activities: number; hours: number; km: number; top: { type: string; count: number }[] };
  flights?: { flown: number; passenger: number };
  restaurants?: number;
  books?: { title: string; author: string | null }[];
};

export type LifeGridResponse = {
  birthdate: string;
  today: string;
  cells: LifeWeekCell[];
};

// Tailwind ramp → hex (full curated palette — mirrors LifeGrid.tsx TAILWIND_HEX)
export const LIFE_PALETTE: Record<string, string> = {
  "slate-400":"#94a3b8","slate-500":"#64748b","slate-600":"#475569",
  "zinc-400":"#a1a1aa","zinc-500":"#71717a","zinc-600":"#52525b",
  "red-400":"#f87171","red-500":"#ef4444","red-600":"#dc2626",
  "orange-400":"#fb923c","orange-500":"#f97316",
  "amber-400":"#fbbf24","amber-500":"#f59e0b",
  "yellow-300":"#fde047","yellow-400":"#facc15",
  "lime-400":"#a3e635","lime-500":"#84cc16",
  "green-400":"#4ade80","green-500":"#22c55e","green-600":"#16a34a",
  "emerald-400":"#34d399","emerald-500":"#10b981","emerald-600":"#059669",
  "teal-400":"#2dd4bf","teal-500":"#14b8a6",
  "cyan-400":"#22d3ee","cyan-500":"#06b6d4",
  "sky-300":"#7dd3fc","sky-400":"#38bdf8","sky-500":"#0ea5e9","sky-600":"#0284c7",
  "blue-300":"#93c5fd","blue-400":"#60a5fa","blue-500":"#3b82f6","blue-600":"#2563eb",
  "indigo-400":"#818cf8","indigo-500":"#6366f1",
  "violet-400":"#a78bfa","violet-500":"#8b5cf6",
  "purple-400":"#c084fc","purple-500":"#a855f7",
  "fuchsia-400":"#e879f9","fuchsia-500":"#d946ef",
  "pink-400":"#f472b6","pink-500":"#ec4899",
  "rose-400":"#fb7185","rose-500":"#f43f5e","rose-600":"#e11d48",
};

async function get<T>(path: string): Promise<T> {
  // Timeout so one slow endpoint can never hang a server-rendered page —
  // callers already .catch() and render without the section.
  const res = await fetch(`${BASE}${path}`, {
    cache: "no-store",
    signal: AbortSignal.timeout(12_000),
  });
  if (!res.ok) throw new Error(`${res.status} ${path}`);
  return res.json();
}

export type GeoFeature = {
  type: "Feature";
  geometry:
    | { type: "LineString"; coordinates: [number, number][] }
    | { type: "Point"; coordinates: [number, number] };
  properties: {
    date?: string;               // present on /tracks-range (which day the segment is from)
    segment_start: string;
    segment_end: string;
    place_name: string | null;
    semantic_type: string | null;
    city: string | null;
    country: string | null;
    activity_type: string | null;  // run/ride/hike/walk/swim/... when this leg overlaps a logged Garmin/Strava activity
    motion: string | null;         // Overland on-device classification (walking/running/cycling/driving→car|scooter/stationary) when no activity applies
    passing?: boolean;             // a ping you were only moving through (car, scooter, train) — route, not a place
    anchor?: [number, number] | null;  // [lng, lat] the place name belongs to (middle point, or the home)
    raw?: boolean;                 // today's pings not processed yet (nightly) — a plain line
    activity_route?: boolean;      // a run/ride the watch recorded while the phone wasn't there: its own line
    activity_id?: string;
    activity_name?: string | null;
  };
};

export type TracksGeoJSON = {
  type: "FeatureCollection";
  features: GeoFeature[];
};

export type ModeOverride = { leg_start: string; leg_end: string; mode: string };

export type HeatmapData = {
  points: [number, number, number][];   // [lat, lng, weight]
  countries: { country: string; days: number }[];
  cities: { city: string; country: string; days: number; region?: string | null }[];
  years: string[];
  distinct_days: number;                // days with any location data (no double counting)
};

export type TopPlace = {
  place: string;
  city: string | null;
  country: string | null;
  days: number;
  visits: number;
  total_hours: number;
};

export type CityStay = {
  city: string;
  country: string;
  region?: string | null;
  first_date: string;
  last_date: string;
  days: number;
};

export type CountryStay = {
  start: string;
  end: string;
  n_days: number;
  cities: string[];
  days: { date: string; mood: number | null; energy: number | null }[];
  trip: { start_date: string; end_date: string; name: string } | null;
};

export type CountryVisits = {
  country: string;
  total_days: number;
  first_visit: string | null;
  last_visit: string | null;
  stays: CountryStay[];
};

export type PlaceDate = {
  date: string;
  city: string | null;
  country: string | null;
  mood: number | null;
  energy: number | null;
  mood_note: string | null;
};

// ── Maps narrative layer (Plan Phase B) ──────────────────────────────────────

export type WorldCoverage = {
  countries_visited: number;
  countries_total: number;
  pct_world: number;
  continents: Record<string, { visited: string[]; visited_count: number; total: number }>;
  country_details: {
    country: string;
    iso2: string | null;
    continent: string;
    first_visit: string;
    last_visit: string;
    total_days: number;
    cities_visited: number;
    lat: number | null;
    lng: number | null;
    manual?: boolean;   // added by hand (visited before tracking existed)
  }[];
  all_countries: Record<string, { iso2: string; continent: string }>;
};

export type FunFactCard = {
  label: string;
  value: string | number;
  unit: string;
  subtitle: string;
  icon: string;
};

export type CurveBucket = {
  bucket: number;                 // distance in meters
  all_time_best: number | null;   // pace s/km at that distance
  last_90d_best: number | null;
};

/** One night (date = the day you woke). Stage % are of time in bed — they add up to 100. */
export type SleepNight = {
  date: string; source: "garmin" | "manual";
  in_bed_s: number | null; asleep_s: number | null;
  deep_s: number | null; light_s: number | null; rem_s: number | null; awake_s: number | null;
  deep_pct: number | null; light_pct: number | null; rem_pct: number | null; awake_pct: number | null;
  score: number | null; bed: string | null; wake: string | null;
  resting_hr: number | null; hrv: number | null; respiration: number | null; stress: number | null;
  awakenings: number | null; restless: number | null; body_battery: number | null; spo2: number | null;
  naps: { start: string | null; end: string | null; seconds: number }[];
};

export type SleepSummary = {
  nights: number; asleep_s?: number; in_bed_s?: number; efficiency_pct?: number; score?: number | null;
  deep_pct?: number | null; light_pct?: number | null; rem_pct?: number | null; awake_pct?: number | null;
  bed?: string | null; bed_sd_min?: number | null; wake?: string | null; wake_sd_min?: number | null;
  short_nights?: number; debt_s?: number; debt_nights?: number;
  resting_hr?: number | null; hrv?: number | null; respiration?: number | null; stress?: number | null;
  awakenings?: number | null; restless?: number | null; body_battery?: number | null; spo2?: number | null;
  naps?: { count: number; seconds: number; avg_s: number | null; days: number };
  best?: { date: string; score: number | null; asleep_s: number };
  worst?: { date: string; score: number | null; asleep_s: number };
};

export type SleepPeriod = {
  days: number; start: string; end: string; need_h: number;
  summary: SleepSummary;
  previous: { nights: number; asleep_s?: number; score?: number | null; bed?: string | null; resting_hr?: number | null; hrv?: number | null };
  nights: SleepNight[];
  /** From your nap tags (duration + time you woke), plus Garmin-detected naps on untagged days. */
  naps: { date: string; start: string | null; end: string | null; seconds: number | null; source: "tag" | "garmin" }[];
  by_weekday: { label: string; nights: number; asleep_s: number | null; score: number | null; bed: string | null }[];
  by_duty: { key: string; label: string; nights: number; asleep_s: number; score: number | null; bed: string | null; wake: string | null }[];
};

export type NightPoint = { m: number; v: number };
export type HrvLever = { key: string; label: string; with: number; without: number; delta: number;
  n_with: number; n_without: number; tonight: boolean | null };
export type NightHrv = {
  night: number; week: number | null; status: string | null; high_5min: number | null;
  /** Garmin's balanced range (your baseline). */
  range: [number, number] | null; low_below: number | null;
  direction: "low" | "normal" | "high" | null; week_direction: "low" | "normal" | "high" | null;
  reading: { tone: "low" | "ok" | "good" | null; headline: string; detail: string };
  history: { date: string; night: number | null; week: number | null; lo: number | null; hi: number | null }[];
  levers: HrvLever[];
};
/** One night in full (GET /health/sleep/night/{date}); x axis = minutes since falling asleep at `bed_min`. */
export type SleepNightDetail = {
  date: string; need_h: number;
  night: SleepNight & {
    bed_min: number | null; end_m?: number | null;
    timeline: { from: number; to: number; stage: "deep" | "light" | "rem" | "awake" }[];
    series: { hr?: NightPoint[]; hrv?: NightPoint[]; stress?: NightPoint[]; body_battery?: NightPoint[]; respiration?: NightPoint[] };
    score_parts: { key: string; label: string; value: number | null; qualifier: string | null; optimal: [number, number] | null }[];
    feedback: string | null; insight: string | null; need_s: number | null;
    lowest_spo2: number | null; respiration_range: [number, number] | null;
  };
  usual: Partial<SleepSummary>;
  hrv: NightHrv | null;
  prev: string | null; next: string | null;
};

export type Trip = {
  id: number;
  start_date: string;
  end_date: string;                     // last night away from home
  return_date: string | null;           // home-coming/travel-back day (end_date + 1); null if unknown
  primary_country: string | null;
  countries: string[];
  cities: string[];
  total_km: number | null;
  max_distance_from_home_km: number | null;
  name: string;
  auto_name: string | null;
  user_name: string | null;
  cover_photo_path: string | null;
  home_at_start: string | null;
  n_days: number;
  n_nights: number;                     // nights away from home
  passenger_flight_count: number;
  /** Moments in the travel journal (domains/travel); cover_photo_path prefers the journal's cover. */
  moment_count?: number;
  /** Split by hand from the trip before it (trip_splits) — can be joined back. */
  split_from_previous?: boolean;
};

export type PlaceSummary = {
  place: string;
  total_days: number;
  first_visit: string | null;
  last_visit: string | null;
  city: string | null;
  country: string | null;
  lat: number | null;
  lng: number | null;
};

// ─── Restaurants types ────────────────────────────────────────────────────────

export type Restaurant = {
  id: number;
  name: string;
  date_visited: string | null;
  city: string | null;
  country: string | null;
  cuisine: string | null;
  rating_mf: number | null;
  rating_ad: number | null;
  companions: string | null;
  google_maps_url: string | null;
  notes: string | null;
  trip_context: string | null;
  source: string | null;
  created_at: string;
  updated_at: string;
};

export type RestaurantStats = {
  total: number;
  by_year: Record<string, number>;
  by_cuisine: Record<string, number>;
  by_country: Record<string, number>;
  by_city: { city: string; country: string; count: number }[];
  avg_rating_mf: number | null;
  avg_rating_ad: number | null;
  top_rated: { id: number; name: string; city: string | null; country: string | null; cuisine: string | null; rating_mf: number; rating_ad: number | null }[];
};

export type RestaurantFacets = {
  cuisines: string[];
  cities: string[];
  countries: string[];
};

export type RestaurantIn = {
  name: string;
  date_visited?: string;
  city?: string;
  country?: string;
  cuisine?: string;
  rating_mf?: number;
  rating_ad?: number;
  companions?: string;
  google_maps_url?: string;
  notes?: string;
  trip_context?: string;
};

export type Decision = {
  id: string;
  date: string;
  description: string;
  expected_outcome: string | null;
  confidence: number | null;
  horizon_date: string | null;
  actual_outcome: string | null;
  outcome_score: number | null;
  created_at: string;
  resolved_at: string | null;
};

export type DecisionCreate = {
  date: string;
  description: string;
  expected_outcome?: string;
  confidence?: number;
  horizon_date?: string;
};

export type DecisionResolve = {
  actual_outcome: string;
  outcome_score?: number;
};

export type MovementStats = {
  yearly: { year: string; total_km: number; avg_km: number; max_km: number; days_with_data: number }[];
  monthly: { month: string; total_km: number; avg_km: number; days_with_data: number }[];
  weekly: { week: string; week_start: string; total_km: number; days_with_data: number }[];
  top_days: { date: string; km: number; unique_places: number; top_place: string | null; top_place_city: string | null }[];
  summary: { total_km: number; avg_km_per_day: number; max_km: number; days_tracked: number } | Record<string, never>;
};

export interface StepGoal {
  date: string;
  goal: number;
  steps: number | null;
  reached: boolean;
  streak: number;
  includes_today: boolean;
  at_risk: boolean;
}

export const api = {
  day: (date: string) => get<DayDetail>(`/days/${date}`),
  today: () => get<DayDetail>("/days/today"),
  stepGoal: (date: string) => get<StepGoal>(`/days/step-goal/${date}`),
  range: (start: string, end: string) =>
    get<DaySummary[]>(`/days?start=${start}&end=${end}`),
  questionnaire: (date: string) =>
    get<Questionnaire>(`/questionnaire/${date}`),
  tracks: (date: string) => get<TracksGeoJSON>(`/locations/tracks/${date}`),
  heatmap: (year?: number) =>
    get<HeatmapData>(`/locations/heatmap${year ? `?year=${year}` : ""}`),
  topPlaces: (year?: number) =>
    get<TopPlace[]>(`/locations/top-places?limit=30${year ? `&year=${year}` : ""}`),
  cityTimeline: (year?: number) =>
    get<CityStay[]>(`/locations/city-timeline${year ? `?year=${year}` : ""}`),
  placeDates: (place: string, opts?: { year?: number; limit?: number; offset?: number; country?: string }) =>
    get<PlaceDate[]>(
      `/locations/place-dates?place=${encodeURIComponent(place)}` +
        (opts?.year ? `&year=${opts.year}` : "") +
        (opts?.country ? `&country=${encodeURIComponent(opts.country)}` : "") +
        `&limit=${opts?.limit ?? 100}&offset=${opts?.offset ?? 0}`
    ),
  placeSummary: (place: string, country?: string) =>
    get<PlaceSummary>(
      `/locations/place-summary?place=${encodeURIComponent(place)}` +
        (country ? `&country=${encodeURIComponent(country)}` : "")
    ),
  countryVisits: (country: string, year?: number) =>
    get<CountryVisits>(
      `/locations/country-visits?country=${encodeURIComponent(country)}` +
        (year ? `&year=${year}` : "")
    ),
  movementStats: (year?: number) =>
    get<MovementStats>(`/locations/movement/stats${year ? `?year=${year}` : ""}`),
  worldCoverage: (year?: number) =>
    get<WorldCoverage>(`/locations/world-coverage${year ? `?year=${year}` : ""}`),
  funFacts: (year?: number) =>
    get<{ cards: FunFactCard[] }>(`/locations/fun-facts${year ? `?year=${year}` : ""}`),
  trips: (limit = 100, year?: number) =>
    get<{ trips: Trip[]; total: number }>(`/locations/trips?limit=${limit}${year ? `&year=${year}` : ""}`),
  trip: (start: string, end: string) =>
    get<Trip>(`/locations/trips/${start}/${end}`),
  tracksRange: (start: string, end: string) =>
    get<TracksGeoJSON>(`/locations/tracks-range?start=${start}&end=${end}`),
  modeOverrides: (date: string) =>
    get<ModeOverride[]>(`/locations/mode-overrides/${date}`),
  setModeOverride: (date: string, legStart: string, legEnd: string, mode: string | null) =>
    fetch("/api/locations/mode-override", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ date, leg_start: legStart, leg_end: legEnd, mode }),
    }).then((r) => r.json()),
  trainingCurve: (sport: "run" | "ride" | "swim") =>
    get<CurveBucket[]>(`/training/curve?sport=${sport}&channel=pace`),

  activity: (id: string) => get<ActivityDetail>(`/activities/${id}`),
  activityAnalysis: (id: string) =>
    get<{ analysis: ActivityAnalysis | null }>(`/activities/${id}/analysis`).then((r) => r.analysis),
  activityEfforts: (id: string) =>
    get<{ efforts: ActivityEffort[] }>(`/activities/${id}/efforts`).then((r) => r.efforts),
  activityImpact: (id: string) =>
    get<{ impact: ActivityImpact | null }>(`/activities/${id}/impact`).then((r) => r.impact),
  activityStory: (id: string) => get<ActivityStory>(`/activities/${id}/story`),
  activityProfile: (id: string) => get<RideProfile | null>(`/activities/${id}/profile`),
  activities: (start: string, end: string) =>
    get<Activity[]>(`/activities?start=${start}&end=${end}`),
  syncStatus: () => get<SyncStatus[]>("/activities/sync-status"),

  syncGarmin: async (): Promise<void> => {
    await fetch(`${BASE}/sync/garmin`, { method: "POST", cache: "no-store" }).catch(() => {});
  },
  // Force-refresh a day's full Garmin picture now (activities + stress/energy/HR).
  // Returns immediately; the sync runs in the background on the Pi. Watch the
  // 'manual' row from syncStatus() to know when it has landed.
  syncNow: async (date: string): Promise<void> => {
    await fetch(`${BASE}/sync/now?date=${date}`, { method: "POST", cache: "no-store" }).catch(() => {});
  },
  syncStrava: async (): Promise<void> => {
    await fetch(`${BASE}/sync/strava`, { method: "POST", cache: "no-store" }).catch(() => {});
  },

  patch: async (date: string, body: DayPatch): Promise<DayDetail> => {
    const res = await fetch(`${PROXY_BASE}/api/days/${date}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`PATCH failed ${res.status}`);
    return res.json();
  },

  deletePhoto: async (date: string): Promise<void> => {
    const res = await fetch(`${PROXY_BASE}/api/days/${date}/photo`, { method: "DELETE" });
    if (!res.ok) throw new Error(`deletePhoto failed ${res.status}`);
  },

  contacts: () => get<Contact[]>("/contacts"),

  createContact: async (body: { name: string; emoji?: string; group_?: string }): Promise<Contact> => {
    const res = await fetch(`${PROXY_BASE}/api/contacts`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`createContact failed ${res.status}`);
    return res.json();
  },

  updateContact: async (id: number, body: { name?: string; emoji?: string | null; group_?: string | null; birthday?: string | null }): Promise<Contact> => {
    const res = await fetch(`${PROXY_BASE}/api/contacts/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const detail = await res.json().catch(() => null);
      throw new Error(detail?.detail ?? `updateContact failed ${res.status}`);
    }
    return res.json();
  },

  deleteContact: async (id: number): Promise<void> => {
    const res = await fetch(`${PROXY_BASE}/api/contacts/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error(`deleteContact failed ${res.status}`);
  },

  setCompanions: async (date: string, contactIds: number[]): Promise<string[]> => {
    const res = await fetch(`${PROXY_BASE}/api/days/${date}/companions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ contact_ids: contactIds }),
    });
    if (!res.ok) throw new Error(`setCompanions failed ${res.status}`);
    return res.json();
  },

  // ─── Aviation ───────────────────────────────────────────────────────────────

  flights: (params?: { start?: string; end?: string; dep?: string; arr?: string; role?: string }) => {
    const q = new URLSearchParams();
    if (params?.start) q.set("start", params.start);
    if (params?.end) q.set("end", params.end);
    if (params?.dep) q.set("dep", params.dep);
    if (params?.arr) q.set("arr", params.arr);
    if (params?.role) q.set("role", params.role);
    return get<FlightSummary[]>(`/flights?${q}`);
  },
  flight: (id: string) => get<FlightDetail>(`/flights/${id}`),
  flightStats: () => get<LogbookStats>("/flights/stats"),
  flightCurrency: () => get<CurrencyStatus>("/flights/currency"),
  flightLimits: () => get<FlightTimeLimits>("/flights/limits"),

  nightCalc: (params: { date: string; dep: string; arr: string; off_block: string; on_block: string; takeoff?: string; landing?: string }) => {
    const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v)) as Record<string, string>;
    const q = new URLSearchParams(clean);
    return get<NightCalcResult>(`/flights/night-calc?${q}`);
  },

  licenses: () => get<PilotLicense[]>("/flights/licenses"),

  createLicense: async (body: PilotLicenseIn): Promise<PilotLicense> => {
    const res = await fetch(`${PROXY_BASE}/api/flights/licenses`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`createLicense failed ${res.status}`);
    return res.json();
  },

  updateLicense: async (id: number, body: PilotLicenseIn): Promise<PilotLicense> => {
    const res = await fetch(`${PROXY_BASE}/api/flights/licenses/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`updateLicense failed ${res.status}`);
    return res.json();
  },

  deleteLicense: async (id: number): Promise<void> => {
    const res = await fetch(`${PROXY_BASE}/api/flights/licenses/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error(`deleteLicense failed ${res.status}`);
  },
  flightAnalytics: () => get<FlightAnalytics>("/flights/analytics"),
  flightPunctuality: (year?: string) =>
    get<FlightPunctuality>(`/flights/punctuality${year ? `?year=${year}` : ""}`),
  flightRoutes: (year?: string) => get<RouteFrequency[]>(`/flights/routes${year ? `?year=${year}` : ""}`),
  flightAirports: (year?: string) => get<AirportVisit[]>(`/flights/airports${year ? `?year=${year}` : ""}`),
  searchAirports: (q: string) => get<AirportInfo[]>(`/flights/airports/search?q=${encodeURIComponent(q)}`),

  createFlight: async (body: FlightIn): Promise<FlightSummary> => {
    const res = await fetch(`${PROXY_BASE}/api/flights`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`createFlight failed ${res.status}`);
    return res.json();
  },

  patchFlight: async (id: string, body: Partial<FlightIn & { notes: string; remarks: string; ifr_seconds: number; landing_rating: number }>): Promise<FlightSummary> => {
    const res = await fetch(`${PROXY_BASE}/api/flights/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`patchFlight failed ${res.status}`);
    return res.json();
  },

  deleteFlight: async (id: string): Promise<void> => {
    const res = await fetch(`${PROXY_BASE}/api/flights/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error(`deleteFlight failed ${res.status}`);
  },

  flightCaptains: () =>
    get<{ raw: string; display: string }[]>("/flights/captains").catch(() => []),

  captainHistory: (name: string) =>
    get<{
      name: string;
      total_flights: number;
      total_block_seconds: number;
      total_night_seconds: number;
      first_flight: string;
      last_flight: string;
      aircraft_types: string[];
      flights: Record<string, unknown>[];
    }>(`/flights/captains/${encodeURIComponent(name)}`).catch(() => null),

  airportFlights: (icao: string) =>
    get<{
      icao: string;
      iata: string | null;
      name: string | null;
      city: string | null;
      country: string | null;
      latitude: number | null;
      longitude: number | null;
      total_movements: number;
      departures: number;
      arrivals: number;
      total_block_seconds: number;
      total_night_seconds: number;
      night_movements: number;
      first_visit: string | null;
      last_visit: string | null;
      flights: Record<string, unknown>[];
    }>(`/flights/airports/${encodeURIComponent(icao)}/flights`).catch(() => null),

  aircraftHistory: (reg: string) =>
    get<{
      registration: string;
      aircraft_type: string | null;
      total_flights: number;
      total_block_seconds: number;
      total_night_seconds: number;
      first_flight: string;
      last_flight: string;
      flights: Record<string, unknown>[];
    }>(`/flights/aircraft/${encodeURIComponent(reg)}`).catch(() => null),

  countryFlights: (country: string) =>
    get<{
      country: string;
      total_movements: number;
      airports: number;
      total_block_seconds: number;
      total_night_seconds: number;
      first_visit: string | null;
      last_visit: string | null;
      flights: Record<string, unknown>[];
    }>(`/flights/countries/${encodeURIComponent(country)}/flights`).catch(() => null),

  // ─── Restaurants ────────────────────────────────────────────────────────────

  restaurants: (params?: { year?: number; date?: string; city?: string; country?: string; cuisine?: string }) => {
    const q = new URLSearchParams();
    if (params?.date) q.set("date", params.date);
    else if (params?.year) q.set("year", String(params.year));
    if (params?.city) q.set("city", params.city);
    if (params?.country) q.set("country", params.country);
    if (params?.cuisine) q.set("cuisine", params.cuisine);
    const qs = q.toString();
    return get<Restaurant[]>(`/restaurants${qs ? `?${qs}` : ""}`);
  },
  restaurantStats: (year?: number) =>
    get<RestaurantStats>(`/restaurants/stats${year ? `?year=${year}` : ""}`),

  restaurantFacets: () =>
    get<RestaurantFacets>(`/restaurants/facets`),

  createRestaurant: async (body: RestaurantIn): Promise<Restaurant> => {
    const res = await fetch(`${PROXY_BASE}/api/restaurants`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`createRestaurant failed ${res.status}`);
    return res.json();
  },

  patchRestaurant: async (id: number, body: Partial<RestaurantIn>): Promise<Restaurant> => {
    const res = await fetch(`${PROXY_BASE}/api/restaurants/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`patchRestaurant failed ${res.status}`);
    return res.json();
  },

  deleteRestaurant: async (id: number): Promise<void> => {
    const res = await fetch(`${PROXY_BASE}/api/restaurants/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error(`deleteRestaurant failed ${res.status}`);
  },

  // ─── Life in Weeks ──────────────────────────────────────────────────────────

  lifeProfile: () => get<LifeProfile>("/life/profile"),
  lifeGrid: () => get<LifeGridResponse>("/life/grid"),
  lifeYear: (age: number) => get<LifeYear>(`/life/year/${age}`),
  lifePeriods: () => get<LifePeriod[]>("/life/periods"),
  lifeEvents: () => get<LifeEvent[]>("/life/events"),
  lifeEventsOnThisDay: (date: string) => get<LifeEvent[]>(`/life/events/on-this-day?date=${date}`),
  onThisDay: (date: string) =>
    get<{
      date: string;
      month_day: string;
      years: {
        date: string;
        mood: number | null;
        notes: string | null;
        mood_note: string | null;
        trip_city: string | null;
        restaurants: { name: string; city: string | null; cuisine: string | null; rating_mf: number | null }[];
        books: { title: string; author: string; rating: number | null }[];
      }[];
    }>(`/insights/on-this-day/${date}`),

  // ─── Sleep ──────────────────────────────────────────────────────────────────
  sleepPeriod: (days = 30) => get<SleepPeriod>(`/health/sleep/period?days=${days}`),
  sleepNight: (date: string) => get<SleepNightDetail>(`/health/sleep/night/${date}`),
  sleepSummary: (days = 30) =>
    get<Record<string, number | null>>(`/health/sleep/summary?days=${days}`),
  sleepStages: (days = 60) =>
    get<Record<string, number | null>[]>(`/health/sleep/stages?days=${days}`),
  sleepCorrelations: (days = 90) =>
    get<{ correlations: { metric_a: string; metric_b: string; lag: number; r: number | null; n: number }[] }>(`/health/sleep/correlations?days=${days}`),

  addManualSleep: async (body: { date: string; start_time: string; end_time: string }): Promise<{ status: string; date: string; duration_seconds: number }> => {
    const res = await fetch(`${PROXY_BASE}/api/health/sleep/manual`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const text = await res.text().catch(() => "");
      const detail = (() => { try { return JSON.parse(text).detail as string; } catch { return null; } })();
      throw new Error(detail ?? `addManualSleep failed ${res.status}${text ? `: ${text}` : ""}`);
    }
    return res.json();
  },

  // ─── AI ─────────────────────────────────────────────────────────────────────
  morningBrief: (date: string) =>
    get<{ date: string; brief: string | null; available: boolean }>(`/ai/morning-brief/${date}`),
  aiStatus: () =>
    get<{ ollama_available: boolean; ollama_host: string; model_fast: string; model_default: string }>("/ai/status"),

  upsertProfile: async (body: { birthdate: string; display_name?: string }): Promise<LifeProfile> => {
    const res = await fetch(`${PROXY_BASE}/api/life/profile`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`upsertProfile failed ${res.status}`);
    return res.json();
  },

  createPeriod: async (body: LifePeriodIn): Promise<LifePeriodCreateResponse> => {
    const res = await fetch(`${PROXY_BASE}/api/life/periods`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`createPeriod failed ${res.status}`);
    return res.json();
  },

  patchPeriod: async (id: number, body: Partial<LifePeriodIn>): Promise<LifePeriodCreateResponse> => {
    const res = await fetch(`${PROXY_BASE}/api/life/periods/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`patchPeriod failed ${res.status}`);
    return res.json();
  },

  deletePeriod: async (id: number): Promise<void> => {
    const res = await fetch(`${PROXY_BASE}/api/life/periods/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error(`deletePeriod failed ${res.status}`);
  },

  createEvent: async (body: LifeEventIn): Promise<LifeEvent> => {
    const res = await fetch(`${PROXY_BASE}/api/life/events`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`createEvent failed ${res.status}`);
    return res.json();
  },

  patchEvent: async (id: number, body: Partial<LifeEventIn>): Promise<LifeEvent> => {
    const res = await fetch(`${PROXY_BASE}/api/life/events/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`patchEvent failed ${res.status}`);
    return res.json();
  },

  deleteEvent: async (id: number): Promise<void> => {
    const res = await fetch(`${PROXY_BASE}/api/life/events/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error(`deleteEvent failed ${res.status}`);
  },

  // ─── Decisions (Horizon 3) ──────────────────────────────────────────────────

  decisions: (day?: string) =>
    get<Decision[]>(`/decisions${day ? `?day=${day}` : ""}`),
  pendingDecisions: () => get<Decision[]>("/decisions/pending"),

  createDecision: async (body: DecisionCreate): Promise<Decision> => {
    const res = await fetch(`${PROXY_BASE}/api/decisions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`createDecision failed ${res.status}`);
    return res.json();
  },

  resolveDecision: async (id: string, body: DecisionResolve): Promise<Decision> => {
    const res = await fetch(`${PROXY_BASE}/api/decisions/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`resolveDecision failed ${res.status}`);
    return res.json();
  },

  deleteDecision: async (id: string): Promise<void> => {
    const res = await fetch(`${PROXY_BASE}/api/decisions/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error(`deleteDecision failed ${res.status}`);
  },
};

// ─── Formatting helpers ───────────────────────────────────────────────────────

export function fmtDuration(seconds: number | null): string {
  if (!seconds) return "—";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  return m > 0 ? `${h}h ${m}m` : `${h}h`;
}

export function fmtDistance(meters: number | null): string {
  if (!meters) return "—";
  return meters >= 1000
    ? `${(meters / 1000).toFixed(1)} km`
    : `${Math.round(meters)} m`;
}

// Keep this in lockstep with MOOD_STEPS in components/EmojiLabel.tsx — the
// daily view (questionnaire) and the timeline must show the same face per level.
export function moodEmoji(mood: number | null): string {
  if (!mood) return "·";
  if (mood >= 10) return "🥳";
  if (mood >= 9) return "🤩";
  if (mood >= 8) return "😄";
  if (mood >= 7) return "😊";
  if (mood >= 6) return "🙂";
  if (mood >= 5) return "😐";
  if (mood >= 4) return "😕";
  if (mood >= 3) return "😞";
  if (mood >= 2) return "😢";
  return "😭";
}

/** One icon per sport, everywhere (lists, cards, the activity header). Garmin type keys, first match wins:
 *  the specific ones (table tennis, padel, mountain bike, open water) before the general (tennis, bike, swim). */
const ACTIVITY_ICONS: [RegExp, string][] = [
  [/table_?tennis|ping_?pong/, "🏓"],
  [/padel|paddel|paddle_?ball|pickleball|squash|racquet/, "🎾"],
  [/tennis/, "🎾"],
  [/badminton/, "🏸"],
  [/mountain_?bik|mtb|enduro|downhill/, "🚵"],
  [/cycl|bik|ride|gravel|velo/, "🚴"],
  [/run|jog|treadmill|track/, "🏃"],
  [/open_?water/, "🌊"],
  [/swim/, "🏊"],
  [/hik|trek|mountaineer/, "🥾"],
  [/walk/, "🚶"],
  [/strength|gym|weight|crossfit|hiit/, "🏋️"],
  [/yoga|pilates|stretch|mobility|breath/, "🧘"],
  [/snowboard/, "🏂"],
  [/ski|snow/, "⛷️"],
  [/kayak|canoe/, "🛶"],
  [/row/, "🚣"],
  [/surf|sup|stand_?up|paddl/, "🏄"],
  [/elliptical|stair|step/, "🪜"],
  [/climb|boulder/, "🧗"],
  [/golf/, "⛳"],
  [/soccer|football|futsal/, "⚽"],
  [/basketball/, "🏀"],
  [/volleyball/, "🏐"],
  [/box|kickbox|martial/, "🥊"],
  [/dance|zumba/, "💃"],
  [/skat/, "⛸️"],
  [/multi_?sport|triathlon|duathlon/, "🏅"],
  [/stop_?watch|timer/, "⏱️"],
  [/sail/, "⛵"],
  [/fly|glid|paraglid/, "🪂"],
];

export function activityIcon(type: string | null): string {
  const t = type?.toLowerCase() ?? "";
  return ACTIVITY_ICONS.find(([re]) => re.test(t))?.[1] ?? "💪";
}

export function fmtPace(speed_mps: number | null, activity_type: string | null): string {
  if (!speed_mps || speed_mps === 0) return "—";
  const t = activity_type?.toLowerCase() ?? "";
  if (t.includes("cycl") || t.includes("bik") || t.includes("ride")) {
    // km/h for cycling
    return `${(speed_mps * 3.6).toFixed(1)} km/h`;
  }
  // min/km for running
  const secPerKm = 1000 / speed_mps;
  const m = Math.floor(secPerKm / 60);
  const s = Math.round(secPerKm % 60);
  return `${m}:${s.toString().padStart(2, "0")} /km`;
}

// ── Activity analysis (GET /activities/{id}/analysis) ────────────────────────
export interface ZoneShare { zone: string; label: string; lo: number; hi: number | null; secs: number; pct: number }
export interface Climb {
  from_km: number; to_km: number; length_km: number; gain_m: number; avg_grade: number; max_grade: number;
  duration_s: number | null; vam: number | null; avg_hr: number | null; avg_w: number | null; category: string | null;
}
export interface IntervalRep {
  start_km: number | null; secs: number; dist_m: number | null; pace_s_km: number | null;
  avg_hr: number | null; max_hr: number | null; zone_reached: string | null; avg_w: number | null;
  recovery_s: number | null;
}

export interface AnalysisIntervals {
  source: "power" | "pace"; reps: IntervalRep[]; count: number; work_s: number; avg_rep_s: number;
  avg_pace_s_km: number | null; avg_hr: number | null; max_hr: number | null; avg_w: number | null;
  fade_pct: number | null; avg_recovery_s: number | null;
}

/** A steady stretch of a trainer ride (domains/health/workout_blocks.blocks). */
export interface PowerBlock {
  start_s: number; secs: number; avg_w: number; pct_ftp: number | null; zone: string | null;
  avg_hr: number | null; max_hr: number | null; avg_cad: number | null;
}

/** One prescribed step (as pushed to MyWhoosh / the watch) against what was done in its window. */
export interface WorkoutStep {
  label: string; zone: string; work: boolean; secs: number; rep: number | null; reps: number | null;
  start_s: number; done_s: number; status: "done" | "partial" | "skipped";
  target_lo?: number; target_hi?: number; avg_w?: number | null; pct_ftp?: number;
  avg_hr?: number; max_hr?: number; avg_cad?: number; pace_s_km?: number | null;
  verdict?: "on" | "below" | "above";
}

export interface WorkoutSteps {
  offset_s: number; rows: WorkoutStep[]; planned_s: number;
  work: { avg_w: number; target_lo: number | null; target_hi: number | null; secs: number; avg_hr: number | null;
          pct_ftp: number | null; verdict: "on" | "below" | "above" | null } | null;
  work_done: number; work_planned: number; skipped: string[];
}

export interface ActivityAnalysis {
  sport: "ride" | "run" | "swim" | "hike" | "other";
  indoor: boolean;
  moving_s: number;
  elapsed_s: number;
  temp_c: { avg: number; min: number; max: number } | null;
  hr: {
    avg: number; max: number; zones: ZoneShare[]; max_hr: number | null; threshold_hr: number | null;
    above_threshold_min: number | null; peak_5min: number | null; peak_20min: number | null;
    drift_bpm: number | null; decoupling_pct: number | null; durability: "durable" | "borderline" | "fading" | null;
    verdict: string;
    plan: { zone: string; pct_at_or_below: number; ok: boolean; reps?: number; reps_reaching?: number } | null;
  } | null;
  pace: {
    avg_mps: number; max_mps: number; moving_s: number; stopped_s: number;
    flat_mps: number | null; climb_mps: number | null; descent_mps: number | null;
    terrain_pct: { climb: number; flat: number; descent: number };
    split: { first_mps: number; second_mps: number; pct: number } | null;
    consistency_cv: number | null; best: Record<string, number>; gap_mps: number | null; verdict: string;
  } | null;
  power: {
    avg: number; np: number | null; max: number; ftp: number | null; if: number | null; vi: number | null;
    tss: number | null; kj: number; wkg: number | null; zones: ZoneShare[] | null;
    bests: { secs: number; label: string; watts: number; wkg: number | null; pct_ftp: number | null }[];
    indoor: boolean; verdict: string;
    /** Set when there was no power meter: watts estimated from physics + the HR line learned on the trainer. */
    estimated?: {
      method: string; mass_kg: number; rider_kg?: number; bike_kg?: number; bike_default?: boolean; cda: number; crr: number; wind: boolean; hr_scale: number;
      climb_agreement_pct: number | null; climb_min: number;
      hr_model: { a: number; b: number; blocks: number; r2: number; rmse_w: number; rides: number; latest: string } | null;
    };
  } | null;
  elevation: {
    gain_m: number; loss_m: number; min_m: number; max_m: number; m_per_km: number; max_grade: number;
    terrain_pct: { climb: number; flat: number; descent: number }; climbs: Climb[]; verdict: string;
  } | null;
  cadence: { avg: number; max: number; unit: string; bands: { band: string; pct: number }[]; verdict: string } | null;
  /** The work set when the stream shows a regular reps/recoveries pattern (from power, else pace). */
  intervals?: AnalysisIntervals | null;
  blocks?: PowerBlock[] | null;
  steps?: WorkoutSteps | null;
  series: {
    x_unit: "km" | "min";
    points: { x: number; hr?: number; spd?: number; alt?: number; pw?: number; cad?: number; grade?: number }[];
  };
}

/** domains/training/plan_projection: race-day fitness at the share of the plan you ride. */
export interface PlanProjection {
  done: { rate: number | null; load_planned: number; load_done: number; sessions: [number, number];
          long: [number, number]; key: [number, number] };
  scenarios: { share: number; yours: boolean; race_eve: number; form: number; peak: number; peak_date: string }[];
  needed_share: number | null; target: number; remaining_load: number; from: string;
  taper?: {
    mode: "standard" | "light"; alt_mode: "standard" | "light"; share: number; drop: number;
    now: { race_eve: number; form: number; peak: number; peak_date: string };
    alt: { race_eve: number; form: number; peak: number; peak_date: string };
    alt_needed_share: number | null;
  };
}

// ── Activity training impact (GET /activities/{id}/impact) ───────────────────
/** GET /training/fitness-summary — fitness/fatigue/form vs the race-day target, and fitness age. */
export interface FitnessSummary {
  load: { fitness: number; fatigue: number; form: number; ramp_per_week: number; ramp_7d: number | null } | null;
  goal: {
    id: number; name: string; race_date: string; weeks_to_race: number; target_fitness: number; pct: number;
    needed_ramp_per_week: number; projected_fitness: number; safe_ramp: number;
    status: "there" | "on track" | "building" | "behind" | "too steep";
    plan?: PlanProjection;
  } | null;
  fitness_age: {
    value: number; source: "daybook" | "garmin" | "estimate"; vo2max: number | null; age: number | null; delta: number | null; as_of: string;
    precise?: number; achievable?: number | null;
    /** daybook source: Garmin's own number alongside, and the single biggest way down */
    garmin?: number | null;
    lever?: { title: string; now: number; target: string; unit: string; years: number } | null;
    components?: Record<string, { value: number | null; target: number | null }>;
  } | null;
  /** Whoop-style day strain (0–21), last 7 days, oldest first. */
  strain: { today: number; today_label: string | null; avg: number; days: { date: string; value: number }[] } | null;
}

export type ClimbAscent = {
  key: string; name: string; kind: string; side: string | null; length_km: number; gain_m: number; avg_pct: number;
  max_pct: number; secs: number; vam: number | null; top_ele: number; nth: number; first_time: boolean; best_vam: boolean;
  /** Physics from gain, length and time (no power meter on the road bike). */
  est_w?: number | null; wkg?: number | null;
};

/** Something a ride went past, at its km. A col that tops a named climb carries the climb's numbers. */
export type ProfileMarker = {
  kind: "col" | "climb" | "village"; km: number; name: string; ele: number | null; first: boolean;
  from_km?: number; gain_m?: number; avg_pct?: number; length_km?: number;
};
/** GET /activities/{id}/profile — elevation along the ride with its cols, climbs and villages. */
export type RideProfile = { km: number; profile: [number, number][]; markers: ProfileMarker[] };

/** GET /activities/{id}/story — what this activity explored and how it sits in the plan. */
export type ActivityStory = {
  explore: {
    sport: string; earlier: number; total_km: number; new_km: number; new_pct: number; new_lines: string[];
    villages: { name: string; place: string; new: boolean; first_date: string | null }[]; new_villages: number;
  } | null;
  plan: { goal: string; streak: number; done_4w: number; planned_4w: number; pct_4w: number | null } | null;
};
export type ClimbsSummary = {
  total: number; ascents: number; metres: number;
  climbs: { key: string; name: string; kind: string; lat: number; lng: number; ele: number; times: number;
            first_date: string; last_date: string; last_activity_id: string; best_vam: number | null; gain_m: number;
            length_km: number; avg_pct: number; sides: string[] }[];
};

export type ColClimbed = {
  osm_id: number; name: string; ele: number | null; lat: number; lng: number; kind: string; times: number;
  first_date: string; last_date: string; last_activity_id: string; sports: string[]; in_mallorca: boolean; on_road: number | null;
};
export type ColsSummary = {
  total: number; visits: number; this_year: number; highest: ColClimbed | null; climbed: ColClimbed[];
  mallorca: { road_total: number; road_climbed: number;
              todo: { osm_id: number; name: string; ele: number | null; lat: number; lng: number; km_from_home: number }[] } | null;
};

export type RouteRide = {
  id: string; date: string; name: string | null; secs: number; km: number; mps: number; hr: number | null; this: boolean;
  overlap_pct: number; same_direction: boolean;
  headwind_kmh: number | null; wind_kmh: number | null; head_pct: number | null; temp_c: number | null; form: number | null;
};

export interface ActivityImpact {
  tss: number | null;
  tss_source: "power" | "device" | "heart rate" | null;
  load: {
    fitness?: number; fitness_delta?: number; fatigue?: number; fatigue_delta?: number;
    form_before?: number | null; form_next?: number; form_label?: string;
    week_tss: number | null; week_share_pct: number | null;
  } | null;
  /** Climbs found in this ride's elevation (≥ 100 m at ≥ 3 %), named after their summit. */
  climbs?: ClimbAscent[];
  /** Cols / passes this activity went over, with how many times you've been there. */
  cols?: { osm_id: number; name: string; ele: number | null; nth: number; total: number; first_time: boolean }[];
  /** Whoop-style 0–21 cardiovascular strain from time in HR zones. */
  strain?: { value: number; trimp: number; label: "light" | "moderate" | "high" | "all out" } | null;
  efficiency: {
    ef: number; n: number; baseline?: number; pct?: number; trend?: null;
    history?: { date: string; ef: number; this?: boolean }[]; verdict?: string;
  } | null;
  race: {
    goal: string; race_km: number; race_climb_m: number; km: number; climb_m: number; km_pct: number;
    climb_pct: number; longest_before_km: number | null; is_longest: boolean; weeks_to_race: number;
    durability: { decoupling_pct: number; ok: boolean; note: string } | null;
    fuel: { carbs_g: number; carbs_g_h: number | null; target_g_h: number | null; items: string[]; ok: boolean } | null;
  } | null;
  /** Same route = GPS tracks overlap ≥ 75 % both ways; compared with rides in the same direction. */
  matched: {
    n: number; n_reverse: number; rank: number; vs_last_pct: number | null;
    best: RouteRide; best_efficiency: RouteRide | null;
    verdict: {
      text: string; read: string | null; vs_date: string; speed_pct: number;
      hr_delta?: number; efficiency_pct?: number; headwind_delta?: number;
    } | null;
    items: RouteRide[];
  } | null;
}

export interface ActivityEffort {
  kind: "dist" | "power"; key: number; label: string; value: number;
  rank_all: number; rank_year: number; n: number; year: number;
  pr: { activity_id: string; date: string; value: number } | null;
}
