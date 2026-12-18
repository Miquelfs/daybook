"use client";

// Chess · Today: the rating against the plan's path, today's checklist, your games (each opens its
// review). The process numbers and habits live on the Progress tab.
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, ShieldCheck } from "lucide-react";
import { Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ActionButton, Block, Chip, Empty, Hero, PageHeader, Panel, Pill, Skeleton, Stat, Stats } from "@/components/ui/kit";
import { AreaPlan } from "@/components/plan/AreaPlan";
import { ChessTabs } from "@/components/chess/ChessTabs";
import { ChessTodayBlock } from "@/components/chess/TodayChecklist";
import { chessApi, clock, pct, RESULT_MARK, tcLabel, type ChessGame, type ChessSummary } from "@/lib/chess-api";

const AXIS = { fontSize: 10, fill: "var(--viz-axis)" };
const TIP = "rounded-lg border border-[#27272A] bg-[#0D0D0F] px-3 py-2 text-xs";
const T = (d: string) => new Date(`${d}T12:00:00`).getTime();
const DAY = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
const LONG = (t: number) => new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

type View = "quarter" | "road";

/** The plan's path: straight lines from where you started to each milestone. */
function pathAt(s: ChessSummary, t: number): number | null {
  const pts = [{ t: T(s.composure.since), r: s.rating.start }, ...s.milestones.map((m) => ({ t: T(m.date), r: m.rating }))];
  for (let i = 1; i < pts.length; i++) {
    if (t <= pts[i].t) {
      const a = pts[i - 1], b = pts[i];
      return t < a.t ? null : Math.round(a.r + ((b.r - a.r) * (t - a.t)) / (b.t - a.t));
    }
  }
  return null;
}

// Your rating with the plan's path (dashed). Quarter: from a month before the plan to the next milestone.
function RoadChart({ s, view }: { s: ChessSummary; view: View }) {
  const next = s.rating.next ?? s.milestones[s.milestones.length - 1];
  const start = T(s.composure.since);
  const from = view === "quarter" ? start - 30 * 86400e3 : T("2026-06-15");
  const to = view === "quarter" ? T(next.date) : T("2027-12-31");
  const actual = s.series.filter((p) => T(p.date) >= from).map((p) => ({ t: T(p.date), rating: p.rating }));
  const stops = [start, ...s.milestones.map((m) => T(m.date))].filter((t) => t <= to);
  if (to > stops[stops.length - 1]) stops.push(to);
  const path = stops.map((t) => ({ t, path: pathAt(s, t) }));
  const vals = [...actual.map((a) => a.rating), ...path.map((p) => p.path ?? 0).filter(Boolean)];
  const lo = view === "quarter" ? Math.floor((Math.min(...vals) - 40) / 50) * 50 : 800;
  const hi = view === "quarter" ? Math.ceil((Math.max(...vals) + 40) / 50) * 50 : 2100;
  const ticks = view === "quarter"
    ? Array.from({ length: 6 }, (_, i) => from + ((to - from) * i) / 5)
    : [T("2026-07-01"), T("2027-01-01"), T("2027-04-01"), T("2027-07-01"), T("2027-10-01"), T("2027-12-31")];
  const fmt = (t: number) => new Date(t).toLocaleDateString("en-GB", view === "quarter" ? { day: "numeric", month: "short" } : { month: "short", year: "2-digit" });
  return (
    <div className="h-44 mt-4 -ml-4">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
          <XAxis dataKey="t" type="number" scale="time" domain={[from, to]} ticks={ticks} tickFormatter={fmt}
                 tick={AXIS} axisLine={false} tickLine={false} allowDuplicatedCategory={false} />
          <YAxis domain={[lo, hi]} tick={AXIS} axisLine={false} tickLine={false} width={40} allowDecimals={false} />
          <ReferenceLine x={Date.now()} stroke="var(--viz-grid)" />
          <Tooltip content={({ active, payload }) => {
            const p = payload?.[0]?.payload as { t: number; rating?: number } | undefined;
            if (!active || !p) return null;
            const plan = pathAt(s, p.t);
            return (
              <div className={TIP}>
                <p className="text-[#A1A1AA]">{LONG(p.t)}</p>
                {p.rating != null && <p className="text-[#FAFAFA]">{p.rating}</p>}
                {plan != null && <p className="text-[#71717A]">plan {plan}{p.rating != null && ` · ${p.rating >= plan ? "+" : "−"}${Math.abs(p.rating - plan)}`}</p>}
              </div>
            );
          }} />
          <Line data={path} dataKey="path" type="linear" stroke="var(--viz-ref)" strokeDasharray="4 4" dot={false} isAnimationActive={false} />
          <Line data={actual} dataKey="rating" type="monotone" stroke="#F59E0B" strokeWidth={1.5} dot={false} isAnimationActive={false}
                activeDot={{ r: 3, fill: "#F59E0B", stroke: "var(--viz-gap)", strokeWidth: 2 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function GameRow({ g }: { g: ChessGame }) {
  const res = g.result === "win" ? "text-emerald-400" : g.result === "loss" ? "text-rose-400" : "text-[#A1A1AA]";
  const tc = tcLabel(g);
  const lichess = g.site === "lichess";
  return (
    <Link href={`/chess/games/${g.id}`} className="flex items-center gap-3 px-4 py-2.5 hover:bg-[#18181B] transition-colors">
      <span className={`w-2 h-2 rounded-full shrink-0 border border-[#52525B] ${g.my_color === "white" ? "bg-[#FAFAFA]" : "bg-[#18181B]"}`}
            title={`You played ${g.my_color}`} />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium truncate">{g.opp_name ?? "?"} <span className="text-[#71717A] font-normal">{g.opp_rating ?? ""}</span>
          {lichess && <span className="ml-2 text-[10px] uppercase tracking-widest text-[#52525B] font-normal" title="Lichess — for puzzles and review, not the rating">Lichess</span>}</p>
        <p className="text-xs text-[#71717A] truncate">
          {g.local_date && DAY(g.local_date)} · {tc}{g.opening ? ` · ${g.opening}` : ""}
          {g.result === "loss" && g.my_clock_end != null ? ` · ${clock(g.my_clock_end)} left` : ""}
        </p>
      </div>
      <div className="flex items-center gap-2 shrink-0 text-xs tabular-nums">
        {(g.loss_streak ?? 0) >= 2 && <span className="text-rose-400">after {g.loss_streak} losses</span>}
        {(g.session_pos ?? 1) > 1 && <Chip title="Game in this session">#{g.session_pos}</Chip>}
        {g.blunders != null
          ? <span className={g.blunders ? "text-rose-400" : "text-[#71717A]"} title="Blunders (engine)">{g.blunders}??</span>
          : <span className="text-[#52525B]" title="Not analysed yet">—</span>}
        {g.result === "loss" && !g.has_lesson && !lichess && <span className="text-[#F59E0B]" title="No lesson line yet">✎</span>}
        <span className={`text-sm w-8 text-right ${res}`}>{RESULT_MARK[g.result]}</span>
      </div>
    </Link>
  );
}

function SyncButton() {
  const qc = useQueryClient();
  const [state, setState] = useState<string | null>(null);
  const sync = async () => {
    setState("…");
    try {
      const r = await chessApi.sync();
      setState(r.changed ? `${r.changed} new` : "up to date");
      qc.invalidateQueries({ queryKey: ["chess-summary"] });
      qc.invalidateQueries({ queryKey: ["chess-today"] });
    } catch (e) {
      setState(e instanceof Error ? e.message : "failed");
    }
  };
  return (
    <button onClick={sync} className="inline-flex items-center gap-1 text-xs text-[#71717A] hover:text-[#F59E0B]">
      <RefreshCw size={12} className={state === "…" ? "animate-spin" : ""} />{state && state !== "…" ? state : "Sync"}
    </button>
  );
}

export function ChessHome() {
  const router = useRouter();
  const [view, setView] = useState<View>("quarter");
  const { data: s, isLoading, error } = useQuery({ queryKey: ["chess-summary"], queryFn: chessApi.summary, staleTime: 60_000 });

  const r = s?.rating;
  const plan = s ? pathAt(s, Date.now()) : null;
  const vsPlan = plan != null && r?.rapid != null ? r.rapid - plan : null;

  return (
    <>
      <PageHeader back={{ href: "/", label: "Today" }} title="Chess" subtitle={`Road to 2000 · rapid 10|0${s ? ` · ${s.account}` : ""}`}
                  right={<ActionButton icon={ShieldCheck} onClick={() => router.push("/chess/gate")}>Before you play</ActionButton>}
                  tabs={<ChessTabs active="/chess" />} />

      {isLoading && <Skeleton h={300} className="mb-8" />}
      {error && <Empty>Chess isn&apos;t answering — is chess.db on the Pi? ({String(error)})</Empty>}

      {s && r && (
        <div className="space-y-8">
          <Hero eyebrow="Rapid rating" value={r.rapid ?? "—"}
                sub={<>
                  {r.delta_7d != null && r.delta_7d !== 0 && <span className={r.delta_7d > 0 ? "text-emerald-400" : "text-rose-400"}>{r.delta_7d > 0 ? "+" : "−"}{Math.abs(r.delta_7d)} this week · </span>}
                  {vsPlan != null && <span className={vsPlan >= 0 ? "text-emerald-400" : "text-rose-400"}>{vsPlan >= 0 ? `${vsPlan} above` : `${-vsPlan} below`} the plan's path · </span>}
                  {r.next ? `${r.next.rating} by ${DAY(r.next.date)}` : "2000 by the end of 2027"}
                </>}
                right={<div className="flex gap-1">
                  <Pill on={view === "quarter"} onClick={() => setView("quarter")}>Quarter</Pill>
                  <Pill on={view === "road"} onClick={() => setView("road")}>To 2000</Pill>
                </div>}>
            <RoadChart s={s} view={view} />
          </Hero>

          <ChessTodayBlock />

          <Block title="Your games" action={<SyncButton />}
                 note="Tap one to review it: the board, where it turned, what the engine found. Lichess games are here for review only — the rating and the plan are chess.com.">
            <Panel className="divide-y divide-[#18181B]">
              {s.recent.length ? s.recent.map((g) => <GameRow key={g.url} g={g} />) : <div className="px-4"><Empty>No games yet.</Empty></div>}
            </Panel>
          </Block>

          <Stats cols={4}>
            <Stat label="Composure" value={s.composure.current} unit={s.composure.current === 1 ? "day" : "days"}
                  sub={s.composure.why ? `last break: ${s.composure.why}` : `best ${s.composure.best} · no chains`} />
            <Stat label="Clock left · losses" value={clock(s.clock_in_losses.median_s)} unit="min"
                  sub={`median, last ${s.clock_in_losses.games} · aim 1–3`} />
            <Stat label="10|0 · 30 days" value={s.ten_30d.games} unit="games" sub={`score ${pct(s.ten_30d.score)}`} />
            <Stat label="This week" value={s.minutes_this_week} unit="min"
                  sub={s.fast_games_this_week ? <span className="text-rose-400">{s.fast_games_this_week} blitz/bullet</span> : "playing time"} />
          </Stats>

          <Block title="Theme of the week" note="On Lichess, accuracy over speed. Counted in today's list.">
            <Chip href={s.theme.url} accent external>{s.theme.label} ↗</Chip>
          </Block>

          <AreaPlan area="chess" />
        </div>
      )}
    </>
  );
}
