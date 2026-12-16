"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { format, parseISO } from "date-fns";
import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { HealthTabs } from "@/components/health/HealthTabs";
import { Block, Empty, Hero, PageHeader, Panel, Skeleton, Stat, Stats } from "@/components/ui/kit";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

type Period = { key: string; label: string; start: string; end: string; avg: number | null; total: number;
  days: number; goal_days: number; prev_avg: number | null };
type StepsReport = {
  goal: number;
  periods: Period[];
  weeks: { start: string; avg: number | null; days: number }[];
  months: { month: string; avg: number | null; days: number }[];
  years: { year: number; avg: number; total: number; days: number; goal_days: number; km: number; partial: boolean;
    best_day: { date: string; steps: number } }[];
  best?: { day: { date: string; steps: number }; week: { start: string; avg: number } | null;
    month: { month: string; avg: number } | null };
  streak?: { current: number; longest: number };
};

const n = (v: number | null | undefined) => (v == null ? "—" : Math.round(v).toLocaleString("en-GB"));
const k = (v: number) => (v ? `${Math.round(v / 1000)}k` : "0");
const AXIS = { tick: { fill: "var(--viz-axis)", fontSize: 10 }, tickLine: false, axisLine: false } as const;
const TIP = {
  contentStyle: { background: "#09090B", border: "1px solid #27272A", borderRadius: 8, fontSize: 12 },
  labelStyle: { color: "#A1A1AA" }, itemStyle: { color: "#FAFAFA" },
};

/** "+8 %" against the same stretch before; neutral ink, green/rose only as the verdict word. */
function vsPrev(p: Period) {
  if (p.avg == null || !p.prev_avg) return undefined;
  const pct = Math.round(((p.avg - p.prev_avg) / p.prev_avg) * 100);
  return (
    <span>
      <span className={pct >= 0 ? "text-emerald-400" : "text-rose-400"}>{pct >= 0 ? "+" : ""}{pct} %</span>
      {" "}vs {n(p.prev_avg)}
    </span>
  );
}

function StepBars({ data, x, fmt, goal }: {
  data: { [k: string]: string | number | null }[]; x: string; fmt: (s: string) => string; goal: number;
}) {
  return (
    <ResponsiveContainer width="100%" height={140}>
      <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: -18 }}>
        <CartesianGrid stroke="var(--viz-grid)" vertical={false} strokeDasharray="2 4" />
        <XAxis dataKey={x} tickFormatter={fmt} minTickGap={24} {...AXIS} />
        <YAxis tickFormatter={k} allowDecimals={false} {...AXIS} />
        <ReferenceLine y={goal} stroke="var(--viz-ref)" strokeDasharray="4 4" />
        <Tooltip {...TIP} cursor={{ fill: "var(--viz-grid)", opacity: 0.4 }} labelFormatter={(l) => fmt(String(l))}
                 formatter={(v) => [`${n(Number(v))} a day`, "Average"]} />
        <Bar dataKey="avg" fill="var(--viz-alt)" radius={[3, 3, 0, 0]} maxBarSize={14} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export default function StepsPage() {
  const { data: r, isLoading } = useQuery<StepsReport>({
    queryKey: ["health-steps"],
    queryFn: () => fetch(`${BASE}/health/steps`).then((x) => x.json()),
  });

  const year = r?.periods.find((p) => p.key === "year");
  const others = r?.periods.filter((p) => p.key !== "year") ?? [];

  return (
    <main className="max-w-2xl mx-auto px-4 pb-20 pt-8">
      <PageHeader back={{ href: "/health", label: "Health" }} title="Steps"
                  subtitle="Average a day — finished days with a reading" tabs={<HealthTabs active="/health" />} />

      {isLoading || !r ? <Skeleton h={420} /> : !r.periods.length ? <Empty>No step data yet.</Empty> : (
        <div className="space-y-8">
          <Hero eyebrow={`${new Date().getFullYear()} so far`} value={n(year?.avg)} unit="steps a day"
                sub={year && <>{vsPrev(year)}{year.prev_avg ? " last year by now" : ""} · {year.goal_days} of {year.days} days ≥ 10k</>} />

          <Stats cols={3}>
            {others.map((p) => (
              <Stat key={p.key} label={p.label} value={n(p.avg)} sub={vsPrev(p) ?? `${p.days} days`} />
            ))}
          </Stats>

          <Block title="Last 52 weeks" note="Average a day each week · dashed line = 10k">
            <Panel className="p-4">
              <StepBars data={r.weeks} x="start" goal={r.goal} fmt={(s) => format(parseISO(s), "d MMM")} />
            </Panel>
          </Block>

          <Block title="Last 24 months">
            <Panel className="p-4">
              <StepBars data={r.months} x="month" goal={r.goal} fmt={(s) => format(parseISO(`${s}-01`), "MMM yy")} />
            </Panel>
          </Block>

          {r.best && (
            <Block title="Bests">
              <Stats cols={3}>
                <Stat label="Day" value={n(r.best.day.steps)} sub={format(parseISO(r.best.day.date), "d MMM yyyy")}
                      href={`/day/${r.best.day.date}`} />
                {r.best.week && <Stat label="Week" value={n(r.best.week.avg)} unit="/ day"
                                      sub={`from ${format(parseISO(r.best.week.start), "d MMM yy")}`} />}
                {r.best.month && <Stat label="Month" value={n(r.best.month.avg)} unit="/ day"
                                       sub={format(parseISO(`${r.best.month.month}-01`), "MMMM yyyy")} />}
                {r.streak && <Stat label="10k streak" value={r.streak.current} unit="days"
                                   sub={`longest ${r.streak.longest}`} />}
              </Stats>
            </Block>
          )}

          <Block title="Year by year">
            <Panel>
              <div className="divide-y divide-[#18181B]">
                {[...r.years].reverse().map((y) => (
                  <div key={y.year} className="px-4 py-2.5 flex items-baseline justify-between gap-3 text-sm">
                    <span className="font-medium w-20">{y.year}{y.partial && <span className="text-xs text-[#71717A] font-normal"> so far</span>}</span>
                    <span className="tabular-nums flex-1">{n(y.avg)} <span className="text-xs text-[#71717A]">/ day</span></span>
                    <span className="text-xs text-[#71717A] tabular-nums text-right">
                      ≈ {n(y.km)} km · {y.goal_days} days ≥ 10k ·{" "}
                      <Link href={`/day/${y.best_day.date}`} className="hover:text-[#FAFAFA]">best {n(y.best_day.steps)}</Link>
                    </span>
                  </div>
                ))}
              </div>
            </Panel>
          </Block>
        </div>
      )}
    </main>
  );
}
