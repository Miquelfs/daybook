"use client";

import { useState } from "react";
import { formLabel } from "@/lib/form";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, AreaChart, Area,
} from "recharts";
import { format, parseISO, subDays, startOfWeek, addDays } from "date-fns";
import { ArrowRight, ChevronRight } from "lucide-react";
import { activityIcon, fmtDuration, fmtDistance, type PlanProjection } from "@/lib/api";
import { SPORT_COLORS, sportOf } from "@/lib/sport";
import { GoalRings } from "@/components/training/GoalRings";
import { localISODate } from "@/lib/dates";
import { loadTssLabel, loadTssTitle, type LoadTss } from "@/lib/load-tss";
import { LoadExplainer, useFitnessSummary } from "@/components/activity/TrainingImpactCard";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// ── types ────────────────────────────────────────────────────────────────────
type Summary = {
  activity_count: number; total_km: number | null; total_hours: number | null; total_elevation_m: number | null;
  avg_hr: number | null; total_tss: number | null; prev_activity_count: number; prev_total_km: number | null;
  prev_label?: string;
};
type WeeklyRow = { week: string; week_start: string; activity_type: string; count: number; km: number; hours: number };
type SportRow = { sport: string; sport_label: string; count: number; km: number; hours: number };
type Act = {
  id: string; date: string; activity_type: string | null; name: string | null; start_time: string | null;
  duration_seconds: number | null; moving_time_seconds: number | null; distance_meters: number | null;
  elevation_gain_meters: number | null; avg_heart_rate: number | null; avg_speed_mps: number | null;
  training_stress_score: number | null;
} & LoadTss;
type LoadRow = { date: string; ctl: number | null; atl: number | null; tsb: number | null; daily_tss: number };
type EffortRef = { activity_id: string; date: string; value: number } | null;
type EffortBest = { kind: "dist" | "power"; key: number; label: string; all_time: EffortRef; this_year: EffortRef; last_90d: EffortRef };
type Curve = { bucket: number; all_time_best: number | null; last_90d_best: number | null }[];
type Rec = { id: string; date: string; name: string | null; distance_meters: number | null; elevation_gain_meters: number | null } | null;
type Week = { week: number; start: string; end: string; phase_label: string; planned_min: number; done_min: number;
              sessions: number; done: number; is_current: boolean; is_past: boolean; recovery: boolean; block?: string | null };
type Overview = {
  goal: { id: number; name: string; race_date: string }; days_until_race: number; current_week: number;
  total_weeks: number; started: boolean; phase_label: string | null; weeks: Week[];
};
type DaySession = { id: number; session_type: string; effective_duration_min: number; intensity_zone: string; status: string };

type Period = { kind: "rolling"; weeks: number } | { kind: "year"; year: number };
const ROLLING = [{ label: "4 weeks", weeks: 4 }, { label: "3 months", weeks: 12 }, { label: "6 months", weeks: 26 }];
const SPORTS = ["ride", "run", "swim", "other"] as const;
const SPORT_LABEL: Record<string, string> = { ride: "Ride", run: "Run", swim: "Swim", other: "Gym & other" };
const TIP = {
  contentStyle: { background: "#09090B", border: "1px solid #27272A", borderRadius: 8, fontSize: 12 },
  labelStyle: { color: "#A1A1AA" }, itemStyle: { color: "#FAFAFA" },
};

const json = <T,>(url: string) => fetch(url, { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)) as Promise<T>;
// round first: 119.6 min is "2h", not "1h60"
const fmtH = (min: number) => {
  const m = Math.round(min);
  return m >= 60 ? `${Math.floor(m / 60)}h${m % 60 ? String(m % 60).padStart(2, "0") : ""}` : `${m}m`;
};
const shortType = (t: string) => t.replace(/^Cycling - /, "").replace(/^Strength - /, "Gym · ");

function Section({ title, action, children }: { title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="mb-8">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-xs text-[#52525B] uppercase tracking-widest">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

function Panel({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <div className={`bg-[#0D0D0F] border border-[#27272A] rounded-2xl ${className}`}>{children}</div>;
}

// ── Mallorca 312 banner ──────────────────────────────────────────────────────
function RaceBanner({ onOpenRace }: { onOpenRace: () => void }) {
  const today = localISODate();
  const { data: goals } = useQuery<{ id: number; race_type: string; race_date?: string }[]>({
    queryKey: ["omyra-goals-active"],
    queryFn: () => json(`${BASE}/race-plans/goals?status=active`),
  });
  const list = Array.isArray(goals) ? goals : [];
  // the next race: the nearest upcoming goal (the 312 until it's run, then the marathon)
  const goal = [...list].sort((a, b) => (a.race_date ?? "").localeCompare(b.race_date ?? ""))
    .find((g) => (g.race_date ?? "") >= today) ?? list[0];
  const { data: ov } = useQuery<Overview>({
    queryKey: ["race-overview", goal?.id],
    queryFn: () => json(`${BASE}/race-plans/goals/${goal!.id}/overview`),
    enabled: !!goal,
  });
  const { data: day } = useQuery<{ sessions: DaySession[] }>({
    queryKey: ["race-today", today],
    queryFn: () => json(`/api/race-plans/day/${today}`),
    enabled: !!goal,
  });
  if (!goal) return null;
  if (!ov?.goal) return <div className="h-44 rounded-2xl bg-[#18181B] animate-pulse mb-8" />;

  const wk = ov.weeks.find((w) => w.is_current);
  const todays = (day?.sessions ?? []).filter((s) => s.status !== "skipped");
  const weekPct = wk && wk.planned_min ? Math.min(100, Math.round((wk.done_min / wk.planned_min) * 100)) : 0;
  const maxMin = Math.max(...ov.weeks.map((w) => w.planned_min), 60);

  return (
    <button onClick={onOpenRace} className="block w-full text-left mb-8 group">
      <Panel className="p-5 overflow-hidden relative transition-colors group-hover:border-[#3F3F46]">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="text-[10px] uppercase tracking-[0.2em] text-[#71717A]">
              {ov.goal.name} · {format(parseISO(ov.goal.race_date), "EEE d MMM yyyy")}
            </p>
            <p className="mt-1 flex items-baseline gap-2">
              <span className="text-4xl font-semibold tracking-tight tabular-nums">{ov.days_until_race}</span>
              <span className="text-sm text-[#A1A1AA]">days to go</span>
            </p>
            <p className="text-xs text-[#A1A1AA] mt-1">
              {ov.started ? `Week ${ov.current_week} of ${ov.total_weeks}` : "Plan starts soon"}
              {ov.phase_label ? ` · ${ov.phase_label}` : ""}{wk?.recovery ? " · recovery week" : ""}{wk?.block ? ` · ${wk.block}` : ""}
            </p>
          </div>
          <span className="shrink-0 inline-flex items-center gap-1 text-xs text-[#F59E0B] mt-1">
            Race plan <ArrowRight size={13} className="transition-transform group-hover:translate-x-0.5" />
          </span>
        </div>

        {/* the whole plan, one bar per week — past solid, current amber, future faint */}
        <div className="flex items-end gap-[2px] h-10 mt-4" aria-hidden>
          {ov.weeks.map((w) => (
            <div key={w.week} className="flex-1 rounded-t-sm"
                 style={{
                   height: `${Math.max(8, (w.planned_min / maxMin) * 100)}%`,
                   background: w.is_current ? "#F59E0B" : w.is_past ? "var(--viz-alt)" : "var(--viz-grid)",
                   opacity: w.is_past && w.planned_min && w.done_min / w.planned_min < 0.6 ? 0.5 : 1,
                 }} />
          ))}
        </div>

        <div className="grid grid-cols-2 gap-4 mt-4 pt-4 border-t border-[#27272A]">
          <div>
            <p className="text-[10px] text-[#52525B] uppercase tracking-widest mb-1">This week</p>
            {wk ? (
              <>
                <p className="text-sm tabular-nums"><span className="font-semibold">{fmtH(wk.done_min)}</span>
                  <span className="text-[#71717A]"> / {fmtH(wk.planned_min)} · {wk.done}/{wk.sessions} sessions</span></p>
                <div className="h-1.5 bg-[#18181B] rounded-full overflow-hidden mt-1.5">
                  <div className="h-full rounded-full bg-[#F59E0B]" style={{ width: `${weekPct}%` }} />
                </div>
              </>
            ) : <p className="text-sm text-[#71717A]">—</p>}
          </div>
          <div className="min-w-0">
            <p className="text-[10px] text-[#52525B] uppercase tracking-widest mb-1">Today</p>
            {todays.length === 0 ? (
              <p className="text-sm text-[#A1A1AA]">Rest day</p>
            ) : todays.slice(0, 2).map((s) => (
              <p key={s.id} className="text-sm truncate">
                {s.status === "completed" ? "✓ " : ""}<span className="font-semibold">{shortType(s.session_type)}</span>
                <span className="text-[#71717A]"> · {fmtH(s.effective_duration_min)} {s.intensity_zone}</span>
              </p>
            ))}
          </div>
        </div>
      </Panel>
    </button>
  );
}

// ── form now ─────────────────────────────────────────────────────────────────
/** The day under the cursor: fitness, fatigue and form (themed classes, so it reads on paper too). */
function FitnessTip({ active, payload }: { active?: boolean; payload?: { payload: LoadRow }[] }) {
  const r = active ? payload?.[0]?.payload : undefined;
  if (!r || r.ctl == null) return null;
  const form = r.ctl - (r.atl ?? 0);
  return (
    <div className="rounded-lg border border-[#27272A] bg-[#0D0D0F] px-3 py-2 text-xs tabular-nums">
      <p className="text-[#A1A1AA] mb-0.5">{format(parseISO(r.date), "EEE d MMM")}</p>
      <p>Fitness <span className="font-semibold">{Math.round(r.ctl)}</span></p>
      {r.atl != null && <p className="text-[#71717A]">Fatigue {Math.round(r.atl)} · form {form > 0 ? "+" : ""}{Math.round(form)}</p>}
      {r.daily_tss > 0 && <p className="text-[#71717A]">Load that day {Math.round(r.daily_tss)} TSS</p>}
    </div>
  );
}

function FormCard() {
  const { data } = useQuery<LoadRow[]>({ queryKey: ["training-load-42"], queryFn: () => json(`${BASE}/training/load?range=42`) });
  const rows = (Array.isArray(data) ? data : []).filter((r) => r.ctl != null);
  if (rows.length < 7) return null;
  const last = rows[rows.length - 1];
  const weekAgo = rows[Math.max(0, rows.length - 8)];
  const form = (last.ctl ?? 0) - (last.atl ?? 0);
  const label = formLabel(form).long;
  const dFit = (last.ctl ?? 0) - (weekAgo.ctl ?? 0);
  return (
    <Section title="Form now">
      <Panel className="p-4">
        <div className="grid grid-cols-3 gap-3">
          <div>
            <p className="text-[10px] text-[#52525B] uppercase tracking-widest">Fitness</p>
            <p className="text-2xl font-semibold tabular-nums">{Math.round(last.ctl ?? 0)}</p>
            <p className="text-xs text-[#71717A] tabular-nums">{dFit >= 0 ? "+" : ""}{dFit.toFixed(1)} this week</p>
          </div>
          <div>
            <p className="text-[10px] text-[#52525B] uppercase tracking-widest">Fatigue</p>
            <p className="text-2xl font-semibold tabular-nums">{Math.round(last.atl ?? 0)}</p>
            <p className="text-xs text-[#71717A]">7-day load</p>
          </div>
          <div>
            <p className="text-[10px] text-[#52525B] uppercase tracking-widest">Form</p>
            <p className={`text-2xl font-semibold tabular-nums ${form > 5 ? "text-emerald-400" : form < -30 ? "text-rose-400" : form < -10 ? "text-amber-400" : ""}`}>
              {form > 0 ? "+" : ""}{Math.round(form)}
            </p>
            <p className="text-xs text-[#71717A]">fitness − fatigue</p>
          </div>
        </div>
        <p className="text-sm text-[#A1A1AA] mt-3">{label}</p>
        <GoalFitness fitness={last.ctl ?? 0} />
        <div className="mt-3 -mx-1">
          <ResponsiveContainer width="100%" height={70}>
            <AreaChart data={rows} margin={{ top: 4, right: 4, bottom: 0, left: 4 }}>
              {/* hidden axis: without it the tooltip's label is the row index ("1 Jan" for every point) */}
              <XAxis dataKey="date" hide />
              <Tooltip content={<FitnessTip />} cursor={{ stroke: "var(--viz-axis)", strokeDasharray: "3 3" }} />
              <Area type="monotone" dataKey="ctl" stroke="var(--viz-spd)" fill="var(--viz-spd)" fillOpacity={0.12}
                    strokeWidth={2} dot={false} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
          <p className="text-[10px] text-[#52525B] px-1">Fitness, last 6 weeks</p>
        </div>
        <StrainWeek />
        <FitnessAge />
        <LoadExplainer />
      </Panel>
    </Section>
  );
}

const GOAL_STATUS: Record<string, { text: string; cls: string }> = {
  "there": { text: "at race-day fitness", cls: "text-emerald-400" },
  "on track": { text: "on track at the rate you ride the plan", cls: "text-emerald-400" },
  "behind": { text: "short at your rate — ride more of the plan", cls: "text-amber-400" },
  "building": { text: "building at the pace you need", cls: "text-emerald-400" },
  "too steep": { text: "the gap needs more than a safe build rate", cls: "text-rose-400" },
};

const pct = (x: number) => `${Math.round(x * 100)} %`;

/** What you've ridden of the plan, and race-day fitness at 100 % / 85 % / your rate / 60 % of what's left —
 *  one line folded, the table and the taper open. */
function PlanAccountability({ p, goalId }: { p: PlanProjection; goalId: number }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const qc = useQueryClient();
  const d = p.done;
  const yours = p.scenarios.find((r) => r.yours) ?? p.scenarios[0];
  const t = p.taper;
  const deep = !!t && t.mode === "standard" && t.drop >= 10;

  async function setTaper(mode: string) {
    setBusy(true);
    try {
      await fetch(`/api/race-plans/goals/${goalId}/taper`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode }),
      });
      await qc.invalidateQueries({ queryKey: ["fitness-summary"] });
      qc.invalidateQueries({ queryKey: ["omyra-week"] });
      qc.invalidateQueries({ queryKey: ["omyra-upcoming"] });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-3">
      <button onClick={() => setOpen(!open)} className="w-full text-left group">
        <p className="text-xs text-[#A1A1AA] leading-relaxed">
          {d.rate != null && <>Ridden so far <b className="text-[#FAFAFA]">{pct(d.rate)}</b> of the plan · </>}
          at that rate <b className={yours.race_eve >= p.target ? "text-emerald-400" : "text-[#F59E0B]"}>~{yours.race_eve}</b> on
          race eve
          {p.needed_share != null && <> · need <b className="text-[#FAFAFA]">{pct(p.needed_share)}</b> of what&apos;s left</>}
          {deep && <span className="text-[#F59E0B]"> · deep taper</span>}
          <span className="inline-flex items-center text-[#52525B] group-hover:text-[#A1A1AA] ml-1.5">
            {open ? "less" : "details"}<ChevronRight size={12} className={`transition-transform ${open ? "rotate-90" : ""}`} />
          </span>
        </p>
      </button>

      {open && (
        <div className="mt-2">
          {d.rate != null && (
            <p className="text-[11px] text-[#71717A]">
              Sessions {d.sessions[0]}/{d.sessions[1]}{d.long[1] ? ` · long rides ${d.long[0]}/${d.long[1]}` : ""}
              {d.key[1] ? ` · key ${d.key[0]}/${d.key[1]}` : ""} · by planned load, so a long ride weighs more than a spin
            </p>
          )}
          <table className="w-full text-xs tabular-nums mt-2">
            <thead>
              <tr className="text-[10px] text-[#52525B] uppercase tracking-widest text-right">
                <th className="text-left font-normal py-1">If you ride</th>
                <th className="font-normal">Peak</th>
                <th className="font-normal">Race eve</th>
                <th className="font-normal">Form</th>
              </tr>
            </thead>
            <tbody>
              {p.scenarios.map((r) => {
                const there = r.race_eve >= p.target;
                return (
                  <tr key={r.share} className={`text-right border-t border-[#18181B] ${r.yours ? "text-[#FAFAFA]" : "text-[#A1A1AA]"}`}>
                    <td className="text-left py-1.5">
                      {r.share >= 1 ? "everything" : pct(r.share)}
                      {r.yours && <span className="text-[#F59E0B]"> · your rate</span>}
                    </td>
                    <td title={`around ${format(parseISO(r.peak_date), "d MMM")}`}>~{r.peak}</td>
                    <td className={there ? "text-emerald-400" : r.yours ? "text-[#F59E0B]" : ""}>~{r.race_eve}</td>
                    <td>{r.form > 0 ? "+" : ""}{r.form}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="text-xs text-[#A1A1AA] mt-2 leading-relaxed">
            {p.needed_share != null
              ? <>To arrive at ~{p.target}, ride at least <b className="text-[#FAFAFA]">{pct(p.needed_share)}</b> of what&apos;s left. </>
              : <>Even the whole plan stays under ~{p.target} — every session counts. </>}
            <span className="text-[#71717A]">Skip the light days first: the long rides and key sessions carry the 312.</span>
          </p>

          {t && (
            <div className="mt-3 pt-3 border-t border-[#18181B]">
              <p className="text-[10px] text-[#52525B] uppercase tracking-widest mb-1.5">
                Taper · {t.mode === "light" ? "lighter" : "the plan's"}
              </p>
              <p className="text-xs text-[#A1A1AA] leading-relaxed">
                At {pct(t.share)} you peak at ~{t.now.peak} and arrive at ~{t.now.race_eve}, form {t.now.form > 0 ? "+" : ""}{t.now.form}
                {t.drop >= 10 ? <> — <span className="text-[#F59E0B]">the taper sheds {t.drop}</span></> : null}.{" "}
                {t.alt_mode === "light" ? "A lighter taper" : "The plan's taper"} (2–3 weeks out ×1.2 / ×1.35, intensity and
                race week unchanged){t.alt_mode === "light" ? " would give" : " gives"}{" "}
                <b className="text-[#FAFAFA]">~{t.alt.race_eve}</b>, form {t.alt.form > 0 ? "+" : ""}{t.alt.form}
                {t.alt_needed_share != null && <> — and you&apos;d need {pct(t.alt_needed_share)} of what&apos;s left</>}.
                <span className="text-[#71717A]"> Fresh is +10 to +25 on race day; well above that is fitness left on the table.</span>
              </p>
              <button onClick={() => setTaper(t.alt_mode)} disabled={busy}
                      className="mt-2 text-xs px-3 py-1.5 rounded-lg border border-[#27272A] text-[#A1A1AA] hover:text-[#FAFAFA] hover:border-[#3F3F46] disabled:opacity-50">
                {busy ? "Re-planning…" : t.alt_mode === "light" ? "Switch to the lighter taper" : "Back to the plan's taper"}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** Fitness now vs the race-day target, with the build rate needed vs the one you're on. */
function GoalFitness({ fitness }: { fitness: number }) {
  const { data } = useFitnessSummary();
  const g = data?.goal, L = data?.load;
  if (!g || !L) return null;
  const st = GOAL_STATUS[g.status];
  const proj = Math.min(100, (g.projected_fitness / g.target_fitness) * 100);
  return (
    <div className="mt-4 pt-4 border-t border-[#27272A]">
      <div className="flex items-baseline justify-between gap-3 text-xs mb-1.5">
        <span className="text-[10px] text-[#52525B] uppercase tracking-widest">{g.name} · race-day fitness</span>
        <span className="tabular-nums text-[#FAFAFA]">{Math.round(fitness)} <span className="text-[#71717A]">/ ~{g.target_fitness} · {g.pct}%</span></span>
      </div>
      <div className="relative h-2 bg-[#18181B] rounded-full overflow-hidden"
           title={g.projected_fitness >= g.target_fitness ? `At your current build rate you'd pass ~${g.target_fitness} before race day` : `At your current build rate: ~${g.projected_fitness} on race day`}>
        <div className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${Math.max(0, proj)}%`, background: "var(--viz-i2)", opacity: 0.5 }} />
        <div className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${g.pct}%`, background: "var(--viz-i4)" }} />
      </div>
      <p className="text-sm mt-2"><span className={st.cls}>{st.text}</span></p>
      {g.plan ? (
        <>
          <PlanAccountability p={g.plan} goalId={g.id} />
          {L.ramp_7d != null && L.ramp_7d > g.safe_ramp
            ? <p className="text-xs text-rose-400 mt-1">This week&apos;s +{L.ramp_7d} is over the safe +{g.safe_ramp}/week — absorb it with easy days before building again.</p>
            : null}
        </>
      ) : g.status !== "there" ? (
        <p className="text-xs text-[#A1A1AA] mt-1 leading-relaxed">
          To reach ~{g.target_fitness} you need <b className="text-[#FAFAFA]">+{g.needed_ramp_per_week} fitness a week</b> for
          the next {Math.max(1, g.weeks_to_race - 2)} weeks, then a 2-week taper.
          {g.status === "building" && L.ramp_7d != null ? (
            <>{" "}This week: <b className="text-[#FAFAFA]">+{L.ramp_7d}</b> — on pace. The 4-week rate
              ({L.ramp_per_week >= 0 ? "+" : ""}{L.ramp_per_week}/week) still holds the weeks before the plan; it catches up
              as they roll out.</>
          ) : (
            <>{" "}Last 4 weeks: {L.ramp_per_week >= 0 ? "+" : ""}{L.ramp_per_week}/week
              {g.projected_fitness < g.target_fitness
                ? <> — if that pace simply continued you&apos;d arrive at ~{g.projected_fitness}, so the build needs to come from the plan&apos;s upcoming weeks.</>
                : L.ramp_per_week > 2 * g.needed_ramp_per_week
                  ? <> — well ahead of what you need, so there&apos;s no need to keep building that fast.</>
                  : <> — enough to get there.</>}</>
          )}
          {L.ramp_7d != null && L.ramp_7d > g.safe_ramp
            ? <>{" "}<span className="text-rose-400">This week&apos;s +{L.ramp_7d} is over the safe +{g.safe_ramp}/week — absorb it with easy days before building again.</span></>
            : <>{" "}<span className="text-[#71717A]">Stay under +{g.safe_ramp}/week to avoid overload.</span></>}
        </p>
      ) : (
        <p className="text-xs text-[#A1A1AA] mt-1">Hold it there and arrive fresh — the taper does the rest.</p>
      )}
    </div>
  );
}

/** Day strain (Whoop-style 0–21) for the last 7 days — every workout that day combined. */
function StrainWeek() {
  const { data } = useFitnessSummary();
  const st = data?.strain;
  if (!st || !st.days.some((d) => d.value > 0)) return null;
  return (
    <div className="mt-4 pt-4 border-t border-[#27272A]">
      <div className="flex items-baseline justify-between gap-3">
        <div>
          <p className="text-[10px] text-[#52525B] uppercase tracking-widest">Strain today</p>
          <p className="text-2xl font-semibold tabular-nums">
            {st.today.toFixed(1)}
            <span className="text-sm font-normal text-[#71717A] ml-2">/ 21{st.today_label ? ` · ${st.today_label}` : " · rest"}</span>
          </p>
        </div>
        <p className="text-xs text-[#71717A] tabular-nums">7-day avg {st.avg.toFixed(1)}</p>
      </div>
      <div className="flex items-end gap-1.5 h-14 mt-2" role="img" aria-label="Strain, last 7 days">
        {st.days.map((d, i) => (
          <div key={d.date} className="flex-1 flex flex-col items-center gap-1 h-full justify-end"
               title={`${format(parseISO(d.date), "EEE d MMM")}: ${d.value.toFixed(1)}`}>
            <div className="w-full rounded-t"
                 style={{ height: `${Math.max(4, (d.value / 21) * 100)}%`,
                          background: i === st.days.length - 1 ? "var(--viz-i4)" : d.value ? "var(--viz-i2)" : "var(--viz-grid)" }} />
          </div>
        ))}
      </div>
      <div className="flex gap-1.5 mt-1">
        {st.days.map((d) => (
          <span key={d.date} className="flex-1 text-center text-[10px] text-[#71717A]">{format(parseISO(d.date), "EEEEE")}</span>
        ))}
      </div>
    </div>
  );
}

const FA_COMPONENT: Record<string, { label: string; fmt: (v: number) => string }> = {
  rhr: { label: "Resting HR", fmt: (v) => `${Math.round(v)} bpm` },
  bmi: { label: "BMI", fmt: (v) => v.toFixed(1) },
  bodyFat: { label: "Body fat", fmt: (v) => `${v.toFixed(1)}%` },
  vigorousDaysAvg: { label: "Vigorous days/wk", fmt: (v) => v.toFixed(1) },
  vigorousMinutesAvg: { label: "Vigorous min/wk", fmt: (v) => `${Math.round(v)}` },
};

/** Fitness age — Daybook's own model (same number as Health), Garmin's alongside; Garmin / VO2max estimate as fallbacks. */
function FitnessAge() {
  const { data } = useFitnessSummary();
  const f = data?.fitness_age;
  if (!f) return null;
  const comps = Object.entries(f.components ?? {}).filter(([k, c]) => FA_COMPONENT[k] && c.value != null);
  return (
    <div className="mt-4 pt-4 border-t border-[#27272A]">
      <div className="flex items-baseline justify-between gap-3">
        <div>
          <p className="text-[10px] text-[#52525B] uppercase tracking-widest">Fitness age</p>
          <p className="text-2xl font-semibold tabular-nums">
            {f.value}
            {f.delta != null && f.delta !== 0 && (
              <span className={`text-sm font-normal ml-2 ${f.delta < 0 ? "text-emerald-400" : "text-amber-400"}`}>
                {f.delta < 0 ? `${-f.delta} years younger` : `${f.delta} years older`} than you are
              </span>
            )}
          </p>
        </div>
        <p className="text-xs text-[#71717A] text-right tabular-nums">
          {f.vo2max ? <>VO₂max {f.vo2max}<br /></> : null}
          {f.source === "daybook" ? (f.garmin != null ? `Garmin says ${f.garmin}` : "Daybook's own")
            : f.source === "garmin" ? "from Garmin" : "rough estimate from VO₂max"}
        </p>
      </div>
      {f.source === "daybook" && f.lever && (
        <p className="text-xs text-[#A1A1AA] mt-2">
          Biggest lever: {f.lever.title} · {f.lever.now}{f.lever.unit ? ` ${f.lever.unit}` : ""} → {f.lever.target}
          <span className="text-emerald-400"> −{f.lever.years} y</span>
          {f.achievable != null && f.achievable < f.value && <span className="text-[#71717A]"> · {f.achievable} reachable</span>}
          {" · "}<Link href="/health" className="underline underline-offset-2 hover:text-[#FAFAFA]">breakdown</Link>
        </p>
      )}
      {comps.length > 0 && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-3">
          {comps.map(([k, c]) => (
            <div key={k}>
              <p className="text-[10px] text-[#52525B] uppercase tracking-widest">{FA_COMPONENT[k].label}</p>
              <p className="text-sm tabular-nums">
                {FA_COMPONENT[k].fmt(c.value!)}
                {c.target != null && <span className="text-[#71717A]"> · target {FA_COMPONENT[k].fmt(c.target)}</span>}
              </p>
            </div>
          ))}
        </div>
      )}
      {f.source === "garmin" && f.achievable != null && f.achievable < f.value && (
        <p className="text-xs text-[#71717A] mt-2">Garmin says {f.achievable} is reachable by hitting those targets.</p>
      )}
      {f.source === "estimate" && (
        <p className="text-xs text-[#71717A] mt-2">Garmin&apos;s own number appears after the next nightly sync.</p>
      )}
    </div>
  );
}

// ── this week ────────────────────────────────────────────────────────────────
function ThisWeek() {
  const mon = startOfWeek(new Date(), { weekStartsOn: 1 });
  const days = Array.from({ length: 7 }, (_, i) => addDays(mon, i));
  const start = localISODate(days[0]), end = localISODate(days[6]), today = localISODate();
  const { data } = useQuery<Act[]>({
    queryKey: ["training-activities", start, end, null],
    queryFn: () => json(`${BASE}/training/activities?start=${start}&end=${end}&limit=50`),
  });
  const acts = Array.isArray(data) ? data : [];
  const totalMin = acts.reduce((a, x) => a + ((x.moving_time_seconds || x.duration_seconds || 0)) / 60, 0);
  return (
    <Section title="This week" action={<span className="text-xs text-[#71717A] tabular-nums">{fmtH(totalMin)} · {acts.length} sessions</span>}>
      <div className="grid grid-cols-7 gap-1.5">
        {days.map((d) => {
          const iso = localISODate(d);
          const mine = acts.filter((a) => a.date === iso);
          const mins = mine.reduce((a, x) => a + ((x.moving_time_seconds || x.duration_seconds || 0)) / 60, 0);
          const isToday = iso === today, future = iso > today;
          return (
            <Link key={iso} href={`/day/${iso}`}
                  className={`rounded-xl border px-1 py-2 flex flex-col items-center gap-1 min-h-[86px] transition-colors ${
                    isToday ? "border-[#F59E0B]/60 bg-[#F59E0B]/10" : "border-[#27272A] bg-[#0D0D0F] hover:border-[#3F3F46]"
                  } ${future ? "opacity-60" : ""}`}>
              <span className="text-[10px] text-[#71717A] uppercase">{format(d, "EEEEE")}</span>
              <span className={`text-sm font-semibold tabular-nums ${isToday ? "text-[#F59E0B]" : ""}`}>{format(d, "d")}</span>
              <span className="flex flex-wrap justify-center gap-0.5 text-sm leading-none">
                {mine.slice(0, 3).map((a) => <span key={a.id}>{activityIcon(a.activity_type)}</span>)}
              </span>
              {mins > 0 && <span className="text-[10px] text-[#A1A1AA] tabular-nums">{fmtH(mins)}</span>}
            </Link>
          );
        })}
      </div>
    </Section>
  );
}

// ── activity row ─────────────────────────────────────────────────────────────
function paceOf(a: Act): string | null {
  if (!a.avg_speed_mps) return null;
  const s = sportOf(a.activity_type);
  if (s === "run" || /walk|hik/i.test(a.activity_type ?? "")) {
    const spk = 1000 / a.avg_speed_mps;
    return `${Math.floor(spk / 60)}:${String(Math.round(spk % 60)).padStart(2, "0")} /km`;
  }
  return `${(a.avg_speed_mps * 3.6).toFixed(1)} km/h`;
}

function ActivityRow({ a }: { a: Act }) {
  const color = SPORT_COLORS[sportOf(a.activity_type)];
  const pace = paceOf(a);
  return (
    <Link href={`/activity/${encodeURIComponent(a.id)}`}
          className="flex items-center gap-3 px-3 py-3 hover:bg-[#18181B] transition-colors">
      <span className="w-9 h-9 rounded-full flex items-center justify-center text-base shrink-0"
            style={{ background: `color-mix(in srgb, ${color} 16%, transparent)` }}>
        {activityIcon(a.activity_type)}
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-sm truncate">{a.name ?? a.activity_type ?? "Activity"}</p>
        <p className="text-xs text-[#71717A] tabular-nums truncate">
          {format(parseISO(a.date), "EEE d MMM")}
          {a.distance_meters ? ` · ${fmtDistance(a.distance_meters)}` : ""}
          {` · ${fmtDuration(a.moving_time_seconds || a.duration_seconds)}`}
          {pace ? ` · ${pace}` : ""}
          {a.elevation_gain_meters && a.elevation_gain_meters > 50 ? ` · ↑${Math.round(a.elevation_gain_meters)} m` : ""}
        </p>
      </div>
      {loadTssLabel(a) ? (
        <span title={loadTssTitle(a)} className="text-[10px] px-1.5 py-0.5 rounded bg-[#18181B] text-[#A1A1AA] tabular-nums shrink-0">
          {loadTssLabel(a)}
        </span>
      ) : null}
      <ChevronRight size={14} className="text-[#3F3F46] shrink-0" />
    </Link>
  );
}

// ── main ─────────────────────────────────────────────────────────────────────
export function TrainingOverview({ onOpenRace }: { onOpenRace: () => void }) {
  const [period, setPeriod] = useState<Period>({ kind: "rolling", weeks: 12 });
  const [filter, setFilter] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const thisYear = new Date().getFullYear();
  const { data: yearsRaw } = useQuery<number[]>({ queryKey: ["training-years"], queryFn: () => json(`${BASE}/training/years`) });
  const years = (Array.isArray(yearsRaw) ? yearsRaw : []).filter((y) => y < thisYear).slice(0, 6);

  const isYear = period.kind === "year";
  const start = isYear ? `${period.year}-01-01` : format(subDays(new Date(), period.weeks * 7), "yyyy-MM-dd");
  const end = isYear && period.year < thisYear ? `${period.year}-12-31` : format(new Date(), "yyyy-MM-dd");
  const summaryUrl = isYear ? `${BASE}/training/summary?start=${start}&end=${end}` : `${BASE}/training/summary?days=${period.weeks * 7}`;

  const { data: summary } = useQuery<Summary>({ queryKey: ["training-summary", start, end], queryFn: () => json(summaryUrl) });
  const { data: weeklyRaw } = useQuery<WeeklyRow[]>({ queryKey: ["training-weekly", start, end], queryFn: () => json(`${BASE}/training/weekly?start=${start}&end=${end}`) });
  const { data: sportsRaw } = useQuery<SportRow[]>({ queryKey: ["training-sports", start, end], queryFn: () => json(`${BASE}/training/sport-breakdown?start=${start}&end=${end}`) });
  const { data: actsRaw } = useQuery<Act[]>({
    queryKey: ["training-activities", start, end, filter],
    queryFn: () => json(`${BASE}/training/activities?${new URLSearchParams({ start, end, limit: "100", ...(filter ? { sport: filter } : {}) })}`),
  });
  const { data: records } = useQuery<{ longest_ride: Rec; longest_run: Rec; highest_elevation_ride: Rec }>({ queryKey: ["training-records"], queryFn: () => json(`${BASE}/training/records`) });
  const { data: runCurve } = useQuery<Curve>({ queryKey: ["training-curve-run"], queryFn: () => json(`${BASE}/training/curve?sport=run&channel=pace`) });
  const { data: runEfforts } = useQuery<EffortBest[]>({ queryKey: ["training-efforts", "run"], queryFn: () => json(`${BASE}/training/efforts?sport=run`) });
  const { data: rideEfforts } = useQuery<EffortBest[]>({ queryKey: ["training-efforts", "ride"], queryFn: () => json(`${BASE}/training/efforts?sport=ride`) });
  const { data: bikeCurve } = useQuery<Curve>({ queryKey: ["training-curve-bike"], queryFn: () => json(`${BASE}/training/curve?sport=ride&channel=pace`) });

  const weekly = Array.isArray(weeklyRaw) ? weeklyRaw : [];
  const sports = Array.isArray(sportsRaw) ? sportsRaw : [];
  const acts = Array.isArray(actsRaw) ? actsRaw : [];

  // hours per week, stacked by sport family
  type WeekAgg = { week_start: string; ride: number; run: number; swim: number; other: number };
  const byWeek = new Map<string, WeekAgg>();
  for (const r of weekly) {
    const row = byWeek.get(r.week) ?? { week_start: r.week_start, ride: 0, run: 0, swim: 0, other: 0 };
    row[sportOf(r.activity_type)] += r.hours;
    byWeek.set(r.week, row);
  }
  let weeklyAgg = [...byWeek.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([, v]) => v);
  const monthly = isYear || weeklyAgg.length > 30;
  if (monthly) {
    const byMonth = new Map<string, WeekAgg>();
    for (const w of weeklyAgg) {
      const m = w.week_start.slice(0, 7) + "-01";
      const row = byMonth.get(m) ?? { week_start: m, ride: 0, run: 0, swim: 0, other: 0 };
      for (const k of SPORTS) row[k] += w[k];
      byMonth.set(m, row);
    }
    weeklyAgg = [...byMonth.values()].sort((a, b) => a.week_start.localeCompare(b.week_start));
  }
  const present = SPORTS.filter((s) => weeklyAgg.some((w) => w[s] > 0));

  // sport mix (by time)
  const mix = SPORTS.map((s) => ({ s, hours: sports.filter((x) => sportOf(x.sport) === s).reduce((a, x) => a + x.hours, 0),
                                    km: sports.filter((x) => sportOf(x.sport) === s).reduce((a, x) => a + x.km, 0),
                                    n: sports.filter((x) => sportOf(x.sport) === s).reduce((a, x) => a + x.count, 0) }))
    .filter((m) => m.hours > 0);
  const totalH = mix.reduce((a, m) => a + m.hours, 0);

  const kmDelta = summary?.prev_total_km ? (summary.total_km ?? 0) - summary.prev_total_km : null;
  const nDelta = summary ? summary.activity_count - summary.prev_activity_count : null;

  return (
    <>
      <RaceBanner onOpenRace={onOpenRace} />
      <FormCard />
      <ThisWeek />

      <Section title={isYear ? `Activities · ${period.year}` : "Recent"} action={
        <div className="flex gap-1">
          {[null, "cycling", "running", "swimming"].map((s) => (
            <button key={s ?? "all"} onClick={() => setFilter(s)}
                    className={`px-2 py-1 rounded text-xs transition-colors ${filter === s ? "bg-[#27272A] text-[#FAFAFA]" : "text-[#52525B] hover:text-[#A1A1AA]"}`}>
              {s ? activityIcon(s) : "All"}
            </button>
          ))}
        </div>}>
        <Panel className="overflow-hidden divide-y divide-[#18181B]">
          {acts.slice(0, showAll ? 100 : 6).map((a) => <ActivityRow key={a.id} a={a} />)}
          {acts.length === 0 && <p className="text-sm text-[#71717A] px-4 py-4">No activities in this period.</p>}
          {acts.length > 6 && (
            <button onClick={() => setShowAll(!showAll)} className="w-full text-xs text-[#71717A] hover:text-[#F59E0B] py-2.5">
              {showAll ? "Show less" : `Show all ${acts.length}`}
            </button>
          )}
          <Link href={`/activities${filter ? `?sport=${filter === "cycling" ? "ride" : filter === "running" ? "run" : "swim"}` : ""}`}
                className="block w-full text-center text-xs text-[#71717A] hover:text-[#A1A1AA] py-2.5">
            Every activity — sort, filter, compare →
          </Link>
        </Panel>
      </Section>

      <div className="flex gap-1 bg-[#0D0D0F] border border-[#27272A] rounded-lg p-1 mb-4 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        {[...ROLLING.map((r) => ({ key: `r${r.weeks}`, label: r.label, p: { kind: "rolling", weeks: r.weeks } as Period })),
          { key: `y${thisYear}`, label: "This year", p: { kind: "year", year: thisYear } as Period },
          ...years.map((y) => ({ key: `y${y}`, label: String(y), p: { kind: "year", year: y } as Period }))].map(({ key, label, p }) => {
          const active = p.kind === period.kind && (p.kind === "year" ? p.year === (period as { year: number }).year : p.weeks === (period as { weeks: number }).weeks);
          return (
            <button key={key} onClick={() => setPeriod(p)}
                    className={`shrink-0 px-3 py-1 rounded text-xs font-medium whitespace-nowrap transition-colors ${active ? "bg-[#27272A] text-[#FAFAFA]" : "text-[#52525B] hover:text-[#A1A1AA]"}`}>
              {label}
            </button>
          );
        })}
      </div>

      <Panel className="p-4 mb-8">
        <div className="grid grid-cols-3 gap-3">
          {[
            { label: "Time", value: summary?.total_hours != null ? `${summary.total_hours}h` : "—" },
            { label: "Distance", value: summary?.total_km != null ? `${Math.round(summary.total_km)} km` : "—",
              sub: kmDelta != null ? `${kmDelta >= 0 ? "↑" : "↓"} ${Math.abs(Math.round(kmDelta))} km vs ${summary?.prev_label === "same dates last year" ? "last year" : "prev"}` : null },
            { label: "Climbing", value: summary?.total_elevation_m ? `${summary.total_elevation_m.toLocaleString()} m` : "—" },
          ].map((k) => (
            <div key={k.label}>
              <p className="text-[10px] text-[#52525B] uppercase tracking-widest">{k.label}</p>
              <p className="text-2xl font-semibold tabular-nums">{k.value}</p>
              {k.sub && <p className="text-xs text-[#71717A] tabular-nums">{k.sub}</p>}
            </div>
          ))}
        </div>
        <p className="text-xs text-[#71717A] mt-3 tabular-nums">
          {summary?.activity_count ?? "—"} sessions{nDelta != null ? ` (${nDelta >= 0 ? "+" : ""}${nDelta} vs prev)` : ""}
          {summary?.avg_hr ? ` · avg HR ${summary.avg_hr} bpm` : ""}
          {summary?.total_tss ? ` · ${summary.total_tss} TSS` : ""}
        </p>
      </Panel>

      <Section title={monthly ? "Monthly hours" : "Weekly hours"}>
        <Panel className="p-4">
          <ResponsiveContainer width="100%" height={170}>
            <BarChart data={weeklyAgg} margin={{ top: 4, right: 4, bottom: 0, left: -20 }}>
              <CartesianGrid stroke="var(--viz-grid)" vertical={false} strokeDasharray="2 4" />
              <XAxis dataKey="week_start" tickFormatter={(d) => format(parseISO(d), monthly ? "MMM" : "d MMM")} tick={{ fill: "var(--viz-axis)", fontSize: 11 }}
                     tickLine={false} axisLine={false} interval="preserveStartEnd" minTickGap={24} />
              <YAxis tick={{ fill: "var(--viz-axis)", fontSize: 11 }} tickLine={false} axisLine={false} allowDecimals={false} />
              <Tooltip {...TIP} cursor={{ fill: "var(--viz-grid)", opacity: 0.4 }}
                       formatter={(v, n) => [`${Number(v).toFixed(1)} h`, SPORT_LABEL[String(n)] ?? n]}
                       labelFormatter={(d) => monthly ? format(parseISO(String(d)), "MMMM yyyy") : `Week of ${format(parseISO(String(d)), "d MMM")}`} />
              {present.map((s, i) => (
                <Bar key={s} dataKey={s} stackId="h" fill={SPORT_COLORS[s]} maxBarSize={monthly ? 34 : 26} isAnimationActive={false}
                     radius={i === present.length - 1 ? [4, 4, 0, 0] : [0, 0, 0, 0]} stroke="var(--viz-gap)" strokeWidth={1} />
              ))}
            </BarChart>
          </ResponsiveContainer>
          {present.length > 1 && (
            <div className="flex gap-3 text-xs text-[#71717A] mt-2">
              {present.map((s) => (
                <span key={s} className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: SPORT_COLORS[s] }} />{SPORT_LABEL[s]}</span>
              ))}
            </div>
          )}
        </Panel>
      </Section>

      {mix.length > 0 && (
        <Section title="Sport mix">
          <Panel className="p-4">
            <div className="flex h-3 rounded-full overflow-hidden gap-[2px] mb-4">
              {mix.map((m) => <div key={m.s} style={{ flexGrow: m.hours, flexBasis: 0, background: SPORT_COLORS[m.s] }} />)}
            </div>
            <div className="space-y-2">
              {mix.map((m) => (
                <div key={m.s} className="flex items-center gap-3 text-xs">
                  <span className="w-2 h-2 rounded-full shrink-0" style={{ background: SPORT_COLORS[m.s] }} />
                  <span className="text-[#A1A1AA] w-14">{SPORT_LABEL[m.s]}</span>
                  <span className="text-[#FAFAFA] tabular-nums w-14">{m.hours.toFixed(1)} h</span>
                  <span className="text-[#71717A] tabular-nums flex-1">{m.km ? `${Math.round(m.km)} km · ` : ""}{m.n} sessions</span>
                  <span className="text-[#A1A1AA] tabular-nums">{Math.round((m.hours / totalH) * 100)}%</span>
                </div>
              ))}
            </div>
          </Panel>
        </Section>
      )}

      <section className="mb-8"><GoalRings /></section>

      <Section title="Best efforts">
        {(Array.isArray(rideEfforts) && rideEfforts.length > 0) || (Array.isArray(runEfforts) && runEfforts.length > 0) ? (
          <div className="grid sm:grid-cols-2 gap-3">
            {Array.isArray(rideEfforts) && rideEfforts.length > 0 && <EffortTable title="Cycling" sport="ride" rows={rideEfforts} />}
            {Array.isArray(runEfforts) && runEfforts.length > 0 && <EffortTable title="Running" sport="run" rows={runEfforts} />}
          </div>
        ) : (
        <div className="grid sm:grid-cols-2 gap-3">
          <BestTable title="Cycling" curve={bikeCurve} rows={[[10000, "10K"], [20000, "20K"], [40000, "40K"], [50000, "50K"], [100000, "100K"], [160000, "100 mi"], [200000, "200K"]]}
                     fmt={(s) => `${(3600 / s).toFixed(1)} km/h`} />
          <BestTable title="Running" curve={runCurve} rows={[[1000, "1K"], [5000, "5K"], [10000, "10K"], [21097, "Half"], [42195, "Marathon"]]}
                     fmt={(s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")} /km`} />
        </div>
        )}
      </Section>

      <Section title="Records">
        <div className="grid grid-cols-3 gap-3">
          {[
            { label: "Longest ride", r: records?.longest_ride, v: (r: NonNullable<Rec>) => `${Math.round((r.distance_meters ?? 0) / 1000)} km` },
            { label: "Most climbing", r: records?.highest_elevation_ride, v: (r: NonNullable<Rec>) => `${Math.round(r.elevation_gain_meters ?? 0).toLocaleString()} m` },
            { label: "Longest run", r: records?.longest_run, v: (r: NonNullable<Rec>) => `${((r.distance_meters ?? 0) / 1000).toFixed(1)} km` },
          ].map(({ label, r, v }) => (
            r ? (
              <Link key={label} href={`/activity/${encodeURIComponent(r.id)}`} className="block">
                <Panel className="p-3 h-full hover:border-[#3F3F46] transition-colors">
                  <p className="text-[10px] text-[#52525B] uppercase tracking-widest">{label}</p>
                  <p className="text-lg font-semibold tabular-nums">{v(r)}</p>
                  <p className="text-[10px] text-[#71717A] truncate">{format(parseISO(r.date), "d MMM yyyy")}</p>
                </Panel>
              </Link>
            ) : (
              <Panel key={label} className="p-3"><p className="text-[10px] text-[#52525B] uppercase tracking-widest">{label}</p><p className="text-lg">—</p></Panel>
            )
          ))}
        </div>
      </Section>
    </>
  );
}

function BestTable({ title, curve, rows, fmt }: { title: string; curve: Curve | undefined; rows: [number, string][]; fmt: (s: number) => string }) {
  const map = Object.fromEntries((Array.isArray(curve) ? curve : []).map((c) => [c.bucket, c]));
  const shown = rows.filter(([m]) => map[m]?.all_time_best);
  return (
    <Panel className="overflow-hidden">
      <p className="text-xs text-[#A1A1AA] px-4 pt-3 pb-2">{title}</p>
      {shown.length === 0 && <p className="text-xs text-[#52525B] px-4 pb-3">No data yet.</p>}
      {shown.map(([m, label]) => {
        const b = map[m];
        const recent = b.last_90d_best && b.all_time_best && b.last_90d_best <= b.all_time_best * 1.0001;
        return (
          <div key={m} className="flex items-center justify-between px-4 py-2 border-t border-[#18181B] text-xs">
            <span className="text-[#A1A1AA] w-16">{label}</span>
            <span className="tabular-nums text-[#FAFAFA]">{fmt(b.all_time_best!)}{recent && <span className="text-amber-400"> · PR in 90d</span>}</span>
            <span className="tabular-nums text-[#71717A] text-right w-24">{b.last_90d_best && !recent ? `90d ${fmt(b.last_90d_best)}` : ""}</span>
          </div>
        );
      })}
    </Panel>
  );
}

function clockS(s: number): string {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = Math.round(s % 60);
  const ss = String(sec).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

function EffortTable({ title, sport, rows }: { title: string; sport: "run" | "ride"; rows: EffortBest[] }) {
  const fmt = (r: EffortBest, v: number) =>
    r.kind === "power" ? `${Math.round(v)} W` : clockS(v);
  const sub = (r: EffortBest, v: number) =>
    r.kind === "power" ? "" : sport === "run" ? `${clockS(v / (r.key / 1000))} /km` : `${(r.key / 1000 / (v / 3600)).toFixed(1)} km/h`;
  const dist = rows.filter((r) => r.kind === "dist"), power = rows.filter((r) => r.kind === "power");
  const Line = ({ r }: { r: EffortBest }) => (
    <div className="grid grid-cols-[4.5rem_1fr_auto] items-center gap-2 px-4 py-2 border-t border-[#18181B] text-xs">
      <span className="text-[#A1A1AA]">{r.label}</span>
      {r.all_time ? (
        <Link href={`/activity/${encodeURIComponent(r.all_time.activity_id)}`} className="min-w-0 hover:text-[#F59E0B]">
          <span className="tabular-nums text-[#FAFAFA] font-semibold">{fmt(r, r.all_time.value)}</span>
          <span className="text-[#71717A] tabular-nums"> {sub(r, r.all_time.value)}</span>
          <span className="block text-[10px] text-[#52525B]">{r.all_time.date}</span>
        </Link>
      ) : <span>—</span>}
      <span className="text-right text-[10px] text-[#71717A] tabular-nums leading-tight">
        {r.this_year && r.this_year.activity_id !== r.all_time?.activity_id ? <>this year {fmt(r, r.this_year.value)}</> : r.this_year ? <span className="text-amber-400">PR this year</span> : null}
        {r.last_90d && r.last_90d.activity_id !== r.this_year?.activity_id && <><br />90d {fmt(r, r.last_90d.value)}</>}
      </span>
    </div>
  );
  return (
    <Panel className="overflow-hidden">
      <p className="text-xs text-[#A1A1AA] px-4 pt-3 pb-2">{title}</p>
      {dist.map((r) => <Line key={`d${r.key}`} r={r} />)}
      {power.length > 0 && <p className="px-4 pt-3 pb-1 text-[10px] text-[#52525B] uppercase tracking-widest border-t border-[#27272A]">Power</p>}
      {power.map((r) => <Line key={`p${r.key}`} r={r} />)}
    </Panel>
  );
}
