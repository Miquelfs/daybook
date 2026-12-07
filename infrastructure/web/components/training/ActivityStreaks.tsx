"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { addDays, format, parseISO, startOfWeek } from "date-fns";
import { ArrowRight } from "lucide-react";
import { Block, Empty, Hero, Panel, Pill, Skeleton, Stat, Stats } from "@/components/ui/kit";
import { activityIcon } from "@/lib/api";
import { localISODate } from "@/lib/dates";
import { FAMILY_LABEL, activityTypeLabel, sportFamily, type SportFamily } from "@/lib/sport";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

type Act = {
  id: string; date: string; activity_type: string | null; name: string | null; start_time: string | null;
  duration_seconds: number | null; moving_time_seconds: number | null; distance_meters: number | null;
};

// intensity ramp (themed in globals.css) — the same one as the training log's year heatmap
const HEAT = ["var(--viz-grid)", "var(--viz-i2)", "var(--viz-i3)", "var(--viz-i4)", "var(--viz-i5)"];
const heat = (min: number) => (min <= 0 ? 0 : min < 45 ? 1 : min < 90 ? 2 : min < 180 ? 3 : 4);
const DAY = 86_400_000;
const dayNo = (iso: string) => Math.round(Date.parse(`${iso}T00:00:00Z`) / DAY);
const isoOf = (n: number) => new Date(n * DAY).toISOString().slice(0, 10);
const mins = (a: Act) => ((a.moving_time_seconds || a.duration_seconds) ?? 0) / 60;
const hourOf = (a: Act) => { const m = /[ T](\d{2}):/.exec(a.start_time ?? ""); return m ? Number(m[1]) : null; };
const HOURS = Array.from({ length: 19 }, (_, i) => i + 5);          // 05:00 … 23:00
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

type Run = { len: number; start: number; end: number };

/** Streaks, rests and week streaks from a set of active day numbers. */
function streaks(days: Set<number>, today: number) {
  const sorted = [...days].sort((a, b) => a - b);
  let best: Run = { len: 0, start: 0, end: 0 };
  let longestRest = 0;
  let run: Run | null = null;
  for (let i = 0; i < sorted.length; i++) {
    const d = sorted[i];
    if (run && d === run.end + 1) {
      run.end = d;
      run.len++;
    } else {
      if (run && i > 0) longestRest = Math.max(longestRest, d - run.end - 1);
      run = { len: 1, start: d, end: d };
    }
    if (run.len > best.len) best = { ...run };
  }
  const from = days.has(today) ? today : today - 1;               // a streak is alive until a full day is missed
  let cur = 0;
  while (days.has(from - cur)) cur++;
  const current: Run | null = cur ? { len: cur, start: from - cur + 1, end: from } : null;
  const last = sorted.length ? sorted[sorted.length - 1] : null;
  const restNow = last == null ? 0 : today - last;
  // weeks (Mon-start) with at least one active day, counted back from this week (or last, if this one is empty)
  const monday = (n: number) => n - ((new Date(n * DAY).getUTCDay() + 6) % 7);
  const weeks = new Set(sorted.map(monday));
  let wk = weeks.has(monday(today)) ? monday(today) : monday(today) - 7;
  let weekStreak = 0;
  while (weeks.has(wk)) {
    weekStreak++;
    wk -= 7;
  }
  return { best, current, longestRest: Math.max(longestRest, restNow), restNow, weekStreak };
}

/** Activity streaks — consistency at a glance: every day of the year, when you train, how the weeks go. */
export function ActivityStreaks() {
  const todayIso = localISODate();
  const today = dayNo(todayIso);
  const [family, setFamily] = useState<SportFamily | null>(null);
  const [year, setYear] = useState<number | null>(null);          // null = the last 12 months

  const { data, isLoading } = useQuery<Act[]>({
    queryKey: ["activity-list", "2000-01-01", todayIso],
    queryFn: () => fetch(`${BASE}/training/activities?${new URLSearchParams({ start: "2000-01-01", end: todayIso, limit: "3000" })}`)
      .then((r) => r.json()),
  });
  const all = useMemo(() => (Array.isArray(data) ? data : []), [data]);

  const present = useMemo(() => {
    const n: Partial<Record<SportFamily, number>> = {};
    all.forEach((a) => { const f = sportFamily(a.activity_type); n[f] = (n[f] ?? 0) + 1; });
    return (Object.keys(FAMILY_LABEL) as SportFamily[]).filter((f) => n[f]).map((f) => ({ f, n: n[f]! }));
  }, [all]);
  const acts = useMemo(() => all.filter((a) => !family || sportFamily(a.activity_type) === family), [all, family]);

  const byDay = useMemo(() => {
    const m = new Map<number, Act[]>();
    acts.forEach((a) => { const d = dayNo(a.date); m.set(d, [...(m.get(d) ?? []), a]); });
    return m;
  }, [acts]);
  const s = useMemo(() => streaks(new Set(byDay.keys()), today), [byDay, today]);
  const years = useMemo(() => Array.from(new Set(all.map((a) => Number(a.date.slice(0, 4))))).sort((a, b) => b - a), [all]);

  if (isLoading) return <div className="space-y-6"><Skeleton h={140} /><Skeleton h={200} /><Skeleton h={220} /></div>;
  if (!all.length) return <Empty>No activities yet.</Empty>;

  const last365 = [...byDay.keys()].filter((d) => d > today - 365).length;
  const label = family ? FAMILY_LABEL[family] : "Any sport";

  return (
    <div className="space-y-8">
      <div className="flex gap-1.5 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        <Pill on={family === null} onClick={() => setFamily(null)}>All</Pill>
        {present.map(({ f, n }) => (
          <Pill key={f} on={family === f} onClick={() => setFamily(family === f ? null : f)}>
            {FAMILY_LABEL[f]} <span className="opacity-60 tabular-nums">{n}</span>
          </Pill>
        ))}
      </div>

      <Hero eyebrow={`Current streak · ${label}`} value={s.current?.len ?? 0} unit={(s.current?.len ?? 0) === 1 ? "day" : "days"}
            sub={s.best.len ? `Best ${s.best.len} days · ${format(parseISO(isoOf(s.best.start)), "d MMM yy")} – ${format(parseISO(isoOf(s.best.end)), "d MMM yy")}` : undefined}>
        <div className="mt-4">
          <Stats cols={4}>
            <Stat label="Week streak" value={s.weekStreak} unit={s.weekStreak === 1 ? "week" : "weeks"} sub="weeks with an activity" />
            <Stat label="Since last" value={s.restNow} unit={s.restNow === 1 ? "day" : "days"} sub={`longest gap ${s.longestRest} d`} />
            <Stat label="Active days" value={last365} sub={`last 12 months · ${(last365 / 52).toFixed(1)}/week`} />
            <Stat label="All time" value={byDay.size} unit="days" sub={`${acts.length} sessions`} />
          </Stats>
        </div>
      </Hero>

      <Block title="Every day"
             action={
               <div className="flex gap-1 overflow-x-auto [scrollbar-width:none] max-w-[60%]">
                 <Pill on={year === null} onClick={() => setYear(null)}>12 months</Pill>
                 {years.slice(0, 5).map((y) => <Pill key={y} on={year === y} onClick={() => setYear(y)}>{y}</Pill>)}
               </div>}>
        <YearGrid byDay={byDay} today={today} year={year} current={s.current} best={s.best} />
      </Block>

      <Block title="When you train" note="Start times by weekday — the bigger the dot, the more often.">
        <PunchCard acts={acts} family={family} />
      </Block>

      <Block title="Weeks" note="Active days per week, last 26 weeks.">
        <WeekBars byDay={byDay} today={today} />
      </Block>

      <Block title="By sport" action={<Link href="/activities" className="text-xs text-[#71717A] hover:text-[#A1A1AA] inline-flex items-center gap-1">Find &amp; filter <ArrowRight size={12} /></Link>}>
        <BySport all={all} today={today} />
      </Block>
    </div>
  );
}

/** GitHub-style: a column per week, a square per day, shade = minutes; streaks outlined in amber. */
function YearGrid({ byDay, today, year, current, best }: {
  byDay: Map<number, Act[]>; today: number; year: number | null; current: Run | null; best: Run;
}) {
  const first = year ? dayNo(`${year}-01-01`) : today - 364;
  const last = year ? Math.min(dayNo(`${year}-12-31`), today) : today;
  const gridStart = dayNo(localISODate(startOfWeek(parseISO(isoOf(first)), { weekStartsOn: 1 })));
  const nWeeks = Math.ceil((last - gridStart + 1) / 7);
  const inRun = (d: number, r: Run | null) => !!r && r.len > 1 && d >= r.start && d <= r.end;

  let active = 0, minutes = 0, km = 0;
  for (let d = first; d <= last; d++) {
    const a = byDay.get(d);
    if (!a) continue;
    active++;
    a.forEach((x) => { minutes += mins(x); km += (x.distance_meters ?? 0) / 1000; });
  }
  const months: { col: number; label: string }[] = [];
  for (let w = 0; w < nWeeks; w++) {
    const d = parseISO(isoOf(gridStart + w * 7));
    const prev = w ? parseISO(isoOf(gridStart + (w - 1) * 7)) : null;
    if (!prev || d.getMonth() !== prev.getMonth()) months.push({ col: w, label: format(addDays(d, 6), "MMM") });
  }

  return (
    <Panel className="p-4">
      <div className="flex gap-1.5">
        <div className="grid gap-[2px] text-[9px] text-[#52525B] pt-[14px]" style={{ gridTemplateRows: "repeat(7, minmax(0, 1fr))" }}>
          {["M", "", "W", "", "F", "", "S"].map((l, i) => <span key={i} className="leading-none flex items-center">{l}</span>)}
        </div>
        <div className="flex-1 min-w-0">
          <div className="relative h-3 mb-0.5">
            {months.map((m) => (
              <span key={m.col} className="absolute text-[9px] text-[#52525B]" style={{ left: `${(m.col / nWeeks) * 100}%` }}>{m.label}</span>
            ))}
          </div>
          <div className="grid grid-flow-col gap-[2px]"
               style={{ gridTemplateRows: "repeat(7, auto)", gridTemplateColumns: `repeat(${nWeeks}, minmax(0, 1fr))` }}>
            {Array.from({ length: nWeeks * 7 }, (_, i) => {
              const d = gridStart + Math.floor(i / 7) * 7 + (i % 7);
              const out = d < first || d > last;
              const a = byDay.get(d) ?? [];
              const m = a.reduce((t, x) => t + mins(x), 0);
              const ring = inRun(d, current) ? "#F59E0B" : inRun(d, best) ? "rgba(245,158,11,0.45)" : null;
              const iso = isoOf(d);
              const title = `${format(parseISO(iso), "EEE d MMM yyyy")}${a.length
                ? "\n" + a.map((x) => `${activityTypeLabel(x.activity_type)} · ${Math.round(mins(x))} min${(x.distance_meters ?? 0) > 50 ? ` · ${((x.distance_meters ?? 0) / 1000).toFixed(1)} km` : ""}`).join("\n")
                : " · rest"}`;
              return out ? <span key={i} className="aspect-square" /> : (
                <Link key={i} href={`/day/${iso}`} title={title}
                      className="aspect-square rounded-[2px] hover:opacity-70"
                      style={{ background: HEAT[heat(m)], boxShadow: ring ? `inset 0 0 0 1px ${ring}` : undefined }} />
              );
            })}
          </div>
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 mt-3 text-[10px] text-[#71717A]">
        <span className="tabular-nums">
          <span className="text-[#A1A1AA]">{active}</span> active days · {Math.round(minutes / 60)} h{km >= 1 ? ` · ${Math.round(km).toLocaleString("en-GB")} km` : ""}
        </span>
        <span className="flex items-center gap-1">
          less {HEAT.map((c, i) => <span key={i} className="w-[9px] h-[9px] rounded-[2px] inline-block" style={{ background: c }} />)} more
          <span className="ml-2 inline-flex items-center gap-1"><span className="w-[9px] h-[9px] rounded-[2px] inline-block" style={{ boxShadow: "inset 0 0 0 1px #F59E0B" }} />streak</span>
        </span>
      </div>
    </Panel>
  );
}

/** Weekday × start hour: when the sessions actually happen. */
function PunchCard({ acts, family }: { acts: Act[]; family: SportFamily | null }) {
  const grid = Array.from({ length: 7 }, () => new Array(HOURS.length).fill(0) as number[]);
  let n = 0, beforeNoon = 0;
  const byWd = new Array(7).fill(0);
  acts.forEach((a) => {
    const h = hourOf(a);
    if (h == null) return;
    const wd = (parseISO(a.date).getDay() + 6) % 7;
    const col = Math.min(Math.max(h, 5), 23) - 5;
    grid[wd][col]++;
    byWd[wd]++;
    n++;
    if (h < 12) beforeNoon++;
  });
  if (!n) return <Empty>No start times recorded.</Empty>;
  const max = Math.max(...grid.flat());
  let top = { wd: 0, h: 0, v: 0 };
  grid.forEach((r, wd) => r.forEach((v, i) => { if (v > top.v) top = { wd, h: HOURS[i], v }; }));
  const part = (h: number) => (h < 7 ? "early" : h < 11 ? "morning" : h < 14 ? "midday" : h < 18 ? "afternoon" : h < 21 ? "evening" : "night");
  const busiest = byWd.indexOf(Math.max(...byWd));
  const link = (h: number) => `/activities?${new URLSearchParams({ period: "all", when: part(h), ...(family ? { sport: family } : {}) })}`;

  return (
    <Panel className="p-4">
      <div className="grid gap-y-1 items-center" style={{ gridTemplateColumns: `28px repeat(${HOURS.length}, minmax(0, 1fr))` }}>
        {grid.map((row, wd) => (
          <div key={wd} className="contents">
            <span className="text-[10px] text-[#52525B]">{WEEKDAYS[wd]}</span>
            {row.map((v, i) => {
              const size = v ? 3 + (v / max) * 11 : 2;
              return (
                <div key={i} className="flex items-center justify-center h-4">
                  {v ? (
                    <Link href={link(HOURS[i])} title={`${WEEKDAYS[wd]} ${HOURS[i]}:00 · ${v} session${v > 1 ? "s" : ""}`}
                          className="rounded-full hover:opacity-70"
                          style={{ width: size, height: size, background: v === max ? "#F59E0B" : "var(--viz-i4)" }} />
                  ) : <span className="rounded-full bg-[#18181B]" style={{ width: 2, height: 2 }} />}
                </div>
              );
            })}
          </div>
        ))}
        <span />
        {HOURS.map((h) => <span key={h} className="text-[9px] text-[#52525B] text-center">{h % 3 === 0 ? h : ""}</span>)}
      </div>
      <p className="text-xs text-[#71717A] mt-3">
        Most often <span className="text-[#A1A1AA]">{WEEKDAYS[top.wd]} around {top.h}:00</span> · busiest day {WEEKDAYS[busiest]} ·{" "}
        {Math.round((beforeNoon / n) * 100)} % start before noon
      </p>
    </Panel>
  );
}

/** Active days per week (0–7), oldest left: the rhythm the week streak counts. */
function WeekBars({ byDay, today }: { byDay: Map<number, Act[]>; today: number }) {
  const monday = dayNo(localISODate(startOfWeek(parseISO(isoOf(today)), { weekStartsOn: 1 })));
  const weeks = Array.from({ length: 26 }, (_, i) => {
    const ws = monday - (25 - i) * 7;
    let n = 0, m = 0;
    for (let d = ws; d < ws + 7; d++) {
      const a = byDay.get(d);
      if (a) { n++; m += a.reduce((t, x) => t + mins(x), 0); }
    }
    return { ws, n, h: m / 60 };
  });
  const avg = weeks.slice(0, -1).reduce((t, w) => t + w.n, 0) / 25;
  return (
    <Panel className="p-4">
      <div className="relative flex items-end gap-[3px] h-24">
        <div className="absolute left-0 right-0 border-t border-dashed border-[#3F3F46]" style={{ bottom: `${(avg / 7) * 100}%` }}
             title={`average ${avg.toFixed(1)} days/week`} />
        {weeks.map((w, i) => (
          <div key={w.ws} className="flex-1 h-full flex flex-col justify-end"
               title={`Week of ${format(parseISO(isoOf(w.ws)), "d MMM")}: ${w.n} active day${w.n === 1 ? "" : "s"} · ${w.h.toFixed(1)} h`}>
            <div className="rounded-sm" style={{
              height: w.n ? `${(w.n / 7) * 100}%` : 2,
              background: w.n ? (i === weeks.length - 1 ? "#F59E0B" : "var(--viz-i4)") : "var(--viz-grid)",
            }} />
          </div>
        ))}
      </div>
      <div className="flex justify-between text-[10px] text-[#52525B] mt-1.5">
        <span>{format(parseISO(isoOf(weeks[0].ws)), "d MMM")}</span>
        <span className="tabular-nums">avg {avg.toFixed(1)} days/week · this week in amber</span>
        <span>now</span>
      </div>
    </Panel>
  );
}

/** One row per activity type: sessions, best streak, last time — each opens the filtered list. */
function BySport({ all, today }: { all: Act[]; today: number }) {
  const rows = useMemo(() => {
    const m = new Map<string, Act[]>();
    all.forEach((a) => { if (a.activity_type) m.set(a.activity_type, [...(m.get(a.activity_type) ?? []), a]); });
    return [...m.entries()].map(([type, list]) => {
      const days = new Set(list.map((a) => dayNo(a.date)));
      return { type, n: list.length, best: streaks(days, today).best.len, last: Math.max(...days),
               h: list.reduce((t, a) => t + mins(a), 0) / 60 };
    }).sort((a, b) => b.n - a.n);
  }, [all, today]);
  return (
    <Panel className="overflow-hidden divide-y divide-[#18181B]">
      {rows.map((r) => {
        const ago = today - r.last;
        return (
          <Link key={r.type} href={`/activities?${new URLSearchParams({ type: r.type, period: "all" })}`}
                className="px-4 py-2.5 flex items-center gap-3 hover:bg-[#18181B] transition-colors">
            <span className="text-lg w-7 shrink-0 text-center">{activityIcon(r.type)}</span>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium capitalize truncate">{activityTypeLabel(r.type)}</p>
              <p className="text-xs text-[#71717A] tabular-nums">
                {r.n} session{r.n === 1 ? "" : "s"} · {Math.round(r.h)} h · last {ago === 0 ? "today" : ago === 1 ? "yesterday" : `${ago} days ago`}
              </p>
            </div>
            <div className="text-right shrink-0">
              <p className="text-sm font-semibold tabular-nums">{r.best}</p>
              <p className="text-[10px] text-[#52525B]">best streak</p>
            </div>
          </Link>
        );
      })}
    </Panel>
  );
}
