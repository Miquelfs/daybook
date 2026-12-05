"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ImagePlus } from "lucide-react";
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { HealthTabs } from "@/components/health/HealthTabs";
import { ActionButton, Block, Empty, Hero, PageHeader, Panel, Pill, Skeleton, Stat, Stats } from "@/components/ui/kit";
import { SplitBar } from "@/components/ScreenTimeBlock";
import { ScreenshotImport } from "@/components/screen/ScreenshotImport";
import { CLASS_COLOR, ClassDot, ClassPicker } from "@/components/screen/ClassPicker";
import {
  CLASS_LABEL, fmtMin, screenApi, type ScreenAvg, type ScreenClass, type ScreenReport, type ScreenReportApp,
} from "@/lib/screen-time-api";

const PERIODS = [
  { label: "2W", days: 14 },
  { label: "1M", days: 30 },
  { label: "3M", days: 90 },
  { label: "6M", days: 180 },
  { label: "1Y", days: 365 },
];

const AXIS = { fontSize: 10, fill: "var(--viz-axis)" };
const TOOLTIP_BOX = "rounded-lg border border-[#27272A] bg-[#0D0D0F] px-3 py-2 text-xs";
const KEYS = ["productive", "neutral", "distracting", "unsorted"] as const;
const SHORT = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

/** "+12m" / "−8m" against the period before; for distracting time, down is good. */
function Delta({ now, prev, lowerIsBetter = true }: { now: number | null; prev: number | null; lowerIsBetter?: boolean }) {
  if (now == null || prev == null) return null;
  const d = Math.round(now - prev);
  if (Math.abs(d) < 2) return <span className="text-[#52525B]">same as before</span>;
  const good = lowerIsBetter ? d < 0 : d > 0;
  return <span className={good ? "text-emerald-400" : "text-rose-400"}>{d > 0 ? "+" : "−"}{fmtMin(Math.abs(d))} vs before</span>;
}

function SplitTip({ active, payload, label }: { active?: boolean; payload?: { dataKey: string; value: number }[]; label?: string }) {
  if (!active || !payload?.length || !label) return null;
  const total = payload.reduce((s, p) => s + (p.value || 0), 0);
  return (
    <div className={TOOLTIP_BOX}>
      <p className="text-[#A1A1AA] mb-1">{SHORT(label)} · {fmtMin(total)}</p>
      {payload.filter((p) => p.value > 0).map((p) => (
        <p key={p.dataKey} className="flex items-center gap-1.5 text-[#71717A]">
          <ClassDot cls={p.dataKey === "unsorted" ? null : (p.dataKey as ScreenClass)} />
          {p.dataKey === "unsorted" ? "Unsorted" : CLASS_LABEL[p.dataKey as ScreenClass]} {fmtMin(p.value)}
        </p>
      ))}
    </div>
  );
}

function DaysChart({ report }: { report: ScreenReport }) {
  // A day logged with only a total (typed by hand) shows as all unsorted.
  const data = report.days.map((d) => d.productive == null
    ? { date: d.date, productive: 0, neutral: 0, distracting: 0, unsorted: d.total ?? 0 }
    : { date: d.date, productive: d.productive, neutral: d.neutral ?? 0, distracting: d.distracting ?? 0, unsorted: d.unsorted ?? 0 });
  const top = Math.max(60, ...data.map((d) => d.productive + d.neutral + d.distracting + d.unsorted));
  const step = top > 360 ? 120 : 60;
  return (
    <ResponsiveContainer width="100%" height={200}>
      <BarChart data={data} margin={{ top: 6, right: 4, bottom: 0, left: -24 }} barCategoryGap="18%">
        <CartesianGrid stroke="var(--viz-grid)" vertical={false} />
        <XAxis dataKey="date" tick={AXIS} tickLine={false} axisLine={false} tickFormatter={SHORT} minTickGap={24} />
        <YAxis tick={AXIS} tickLine={false} axisLine={false} domain={[0, Math.ceil(top / step) * step]}
               ticks={Array.from({ length: Math.ceil(top / step) + 1 }, (_, i) => i * step)}
               tickFormatter={(v) => `${v / 60}h`} />
        <Tooltip content={<SplitTip />} cursor={{ fill: "var(--viz-grid)", opacity: 0.4 }} />
        {KEYS.map((k) => (
          <Bar key={k} dataKey={k} stackId="s" fill={CLASS_COLOR[k]} isAnimationActive={false} />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

function WeeksChart({ report }: { report: ScreenReport }) {
  const data = report.weeks.filter((w) => w.days_split > 0);
  if (data.length < 2) return <Empty>The trend shows from the second week with screenshots.</Empty>;
  return (
    <ResponsiveContainer width="100%" height={160}>
      <LineChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: -24 }}>
        <CartesianGrid stroke="var(--viz-grid)" vertical={false} />
        <XAxis dataKey="week" tick={AXIS} tickLine={false} axisLine={false} tickFormatter={SHORT} minTickGap={24} />
        <YAxis tick={AXIS} tickLine={false} axisLine={false} tickFormatter={(v) => fmtMin(v)} width={56} />
        <Tooltip contentStyle={{ background: "#0D0D0F", border: "1px solid #27272A", borderRadius: 8, fontSize: 12 }}
                 labelFormatter={(l) => `Week of ${SHORT(String(l))}`}
                 formatter={(v, n) => [fmtMin(Number(v)), CLASS_LABEL[n as ScreenClass] ?? n]} />
        <Line dataKey="distracting" stroke={CLASS_COLOR.distracting} strokeWidth={2} dot={false} isAnimationActive={false} />
        <Line dataKey="productive" stroke={CLASS_COLOR.productive} strokeWidth={2} dot={false} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  );
}

function AppRow({ app, onPick }: { app: ScreenReportApp; onPick?: (c: ScreenClass | null) => void }) {
  return (
    <li className="px-4 py-2.5 space-y-1.5">
      <div className="flex items-center gap-2">
        <ClassDot cls={app.cls} />
        <span className="text-sm font-medium truncate">{app.name}</span>
        {app.also.length > 0 && <span className="text-xs text-[#52525B] truncate">+ {app.also.join(", ")}</span>}
        <span className="ml-auto text-sm tabular-nums">{fmtMin(app.per_day)}<span className="text-xs text-[#52525B]">/day</span></span>
      </div>
      <div className="flex items-center gap-2 text-xs text-[#71717A]">
        <span>{app.days_used} day{app.days_used === 1 ? "" : "s"} · last <Link href={`/day/${app.last_date}`} className="hover:text-[#A1A1AA]">{SHORT(app.last_date)}</Link></span>
        <span className="ml-auto tabular-nums">
          <Delta now={app.per_day} prev={app.prev_per_day} lowerIsBetter={app.cls !== "productive"} />
        </span>
      </div>
      {onPick && <ClassPicker value={app.cls} onChange={onPick} />}
    </li>
  );
}

function SplitStats({ avg, prev }: { avg: ScreenAvg; prev: ScreenAvg }) {
  return (
    <Stats cols={4}>
      <Stat label="Productive" value={fmtMin(avg.productive)} sub={<Delta now={avg.productive} prev={prev.productive} lowerIsBetter={false} />} />
      <Stat label="Neutral" value={fmtMin(avg.neutral)} />
      <Stat label="Distracting" value={fmtMin(avg.distracting)} sub={<Delta now={avg.distracting} prev={prev.distracting} />} />
      <Stat label="Pickups" value={avg.pickups != null ? Math.round(avg.pickups) : "—"} unit="/day" />
    </Stats>
  );
}

export default function ScreenPage() {
  const qc = useQueryClient();
  const [days, setDays] = useState(30);
  const [importing, setImporting] = useState(false);
  const [filter, setFilter] = useState<ScreenClass | "unsorted" | "all">("all");

  const { data: report, isLoading } = useQuery({
    queryKey: ["screen-time", "report", days],
    queryFn: () => screenApi.report(days),
    staleTime: 5 * 60_000,
  });

  const pick = async (key: string, cls: ScreenClass | null) => {
    await screenApi.setClass(key, cls);
    qc.invalidateQueries({ queryKey: ["screen-time"] });
  };

  const avg = report?.avg;
  const hurting = (report?.apps ?? []).filter((a) => a.cls === "distracting" && a.minutes > 0)
    .sort((a, b) => b.per_day - a.per_day).slice(0, 5);
  const unsorted = (report?.apps ?? []).filter((a) => !a.cls && a.minutes > 0);
  const listed = (report?.apps ?? []).filter((a) => a.minutes > 0 &&
    (filter === "all" || (filter === "unsorted" ? !a.cls : a.cls === filter)));

  return (
    <main className="max-w-2xl mx-auto px-4 pb-20 pt-8">
      <PageHeader back={{ href: "/health", label: "Health" }} title="Screen"
                  subtitle="Phone time — what's productive, what's eating the day"
                  right={
                    <div className="flex gap-1 bg-[#0D0D0F] border border-[#27272A] rounded-lg p-1">
                      {PERIODS.map((p) => (
                        <button key={p.days} onClick={() => setDays(p.days)}
                                className={`px-2.5 py-1 rounded text-xs font-medium transition-colors ${
                                  days === p.days ? "bg-[#27272A] text-[#FAFAFA]" : "text-[#52525B] hover:text-[#A1A1AA]"}`}>
                          {p.label}
                        </button>
                      ))}
                    </div>
                  }
                  tabs={<HealthTabs active="/health/screen" />} />

      {importing && <ScreenshotImport onClose={() => setImporting(false)} />}

      {isLoading || !report || !avg ? <Skeleton h={180} /> : avg.days_logged === 0 ? (
        <Panel className="p-5 space-y-3">
          <Empty>No screen time in this period yet.</Empty>
          <ActionButton icon={ImagePlus} onClick={() => setImporting(true)}>Add yesterday&apos;s screenshot</ActionButton>
        </Panel>
      ) : (
        <div className="space-y-8">
          <Hero eyebrow="Screen time · daily average" value={fmtMin(avg.total)}
                sub={<>{avg.days_logged} days logged · <Delta now={avg.total} prev={report.prev.total} /></>}
                right={<ActionButton icon={ImagePlus} onClick={() => setImporting(true)}>Screenshot</ActionButton>}>
            {avg.days_split > 0 && avg.productive != null && (
              <div className="mt-4 space-y-3">
                <SplitBar className="h-2" split={{ productive: avg.productive ?? 0, neutral: avg.neutral ?? 0,
                                                  distracting: avg.distracting ?? 0, unsorted: avg.unsorted ?? 0 }} />
                <SplitStats avg={avg} prev={report.prev} />
                {((avg.unlisted ?? 0) >= 1 || (avg.unsorted ?? 0) >= 1) && (
                  <p className="text-xs text-[#52525B]">
                    {(avg.unlisted ?? 0) >= 1 && <>Distracting includes {fmtMin(avg.unlisted)}/day the screenshots don&apos;t list (deleted apps). </>}
                    {(avg.unsorted ?? 0) >= 1 && <>{fmtMin(avg.unsorted)}/day in apps not placed yet.</>}
                  </p>
                )}
              </div>
            )}
          </Hero>

          <Block title="Every day">
            <Panel className="p-4"><DaysChart report={report} /></Panel>
          </Block>

          <Block title="Hurting most" note="Distracting apps by minutes a day, against the period before.">
            {hurting.length === 0 ? <Empty>Nothing marked distracting in this period.</Empty> : (
              <Panel><ul className="divide-y divide-[#18181B]">{hurting.map((a) => <AppRow key={a.key} app={a} />)}</ul></Panel>
            )}
          </Block>

          <Block title="Weekly trend" note="Daily average per week — distracting and productive.">
            <Panel className="p-4"><WeeksChart report={report} /></Panel>
          </Block>

          <Block title="Apps & sites"
                 note={unsorted.length > 0
                   ? `${unsorted.length} to place — once per app, it applies to every day (the app and its website count together).`
                   : "Pick a class to change it; it applies to every day."}>
            <div className="flex gap-1.5 overflow-x-auto mb-2">
              {(["all", "unsorted", "distracting", "neutral", "productive"] as const).map((f) => (
                <Pill key={f} on={filter === f} onClick={() => setFilter(f)}>
                  {f === "all" ? "All" : f === "unsorted" ? `Unsorted${unsorted.length ? ` ${unsorted.length}` : ""}` : CLASS_LABEL[f]}
                </Pill>
              ))}
            </div>
            {listed.length === 0 ? <Empty>None.</Empty> : (
              <Panel>
                <ul className="divide-y divide-[#18181B]">
                  {listed.map((a) => <AppRow key={a.key} app={a} onPick={(c) => pick(a.key, c)} />)}
                </ul>
              </Panel>
            )}
          </Block>

          {report.categories.length > 0 && (
            <Block title="Apple's categories" note="Per day, as Screen Time groups them.">
              <Panel>
                <ul className="divide-y divide-[#18181B]">
                  {report.categories.map((c) => (
                    <li key={c.name} className="px-4 py-2.5 flex items-center justify-between text-sm">
                      <span className="text-[#A1A1AA]">{c.name}</span>
                      <span className="tabular-nums">{fmtMin(c.per_day)}</span>
                    </li>
                  ))}
                </ul>
              </Panel>
            </Block>
          )}
        </div>
      )}
    </main>
  );
}
