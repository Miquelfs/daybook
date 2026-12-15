"use client";

// Progress: the process numbers against the quarter's checkpoint (TRAINING_PLAN §6), and the habits
// behind them. Each target row reads: where you started, where you are, where the plan expects you
// today (the tick), and the weekly trend.
import { useQuery } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { useRouter } from "next/navigation";
import { Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, YAxis } from "recharts";
import { ActionButton, Block, Empty, PageHeader, Panel, Skeleton, Stat, Stats } from "@/components/ui/kit";
import { ChessTabs } from "@/components/chess/ChessTabs";
import { chessApi, clock, pct, type ChessSummary, type ProcessAgg } from "@/lib/chess-api";

const TIP = "rounded-lg border border-[#27272A] bg-[#0D0D0F] px-3 py-2 text-xs";
const T = (d: string) => new Date(`${d}T12:00:00`).getTime();
const DAY = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

const FLAG_LABEL: Record<string, string> = {
  lost_with_time: "Lost with time on the clock",
  rushed_middlegame: "Rushed the middlegame (< 5 s a move)",
  fast_blunders: "A blunder played in under 5 s",
  unpunished: "Their blunder left unpunished",
  pawn_f3: "Early f3", pawn_g4: "Early g4", pawn_f6: "Early …f6", pawn_g5: "Early …g5",
  early_queen: "Queen out before move 6",
  not_castled: "Not castled by move 10",
};
const CHAIN_LABEL: Record<string, string> = {
  first: "First game of a session", after_win: "Straight after a win or draw",
  after_1_loss: "Straight after 1 loss", after_2_losses: "Straight after 2+ losses",
};

type Row = {
  label: string; now: number | null | undefined; base: number; target: number; lower: boolean;
  fmt: (x: number) => string; key: keyof ProcessAgg; unit?: string;
};

/** A weekly trend with the target as a dashed line; hover for each week. */
function Spark({ s, k, target, fmt }: { s: ChessSummary; k: keyof ProcessAgg; target: number; fmt: (x: number) => string }) {
  const data = s.process.series.filter((w) => w[k] != null).map((w) => ({ week: w.week, v: w[k] as number, games: w.games }));
  if (data.length < 3) return <p className="text-[10px] text-[#52525B] w-28 text-right">trend after 3 weeks</p>;
  const vals = [...data.map((d) => d.v), target];
  return (
    <div className="w-28 h-9">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 4, right: 2, bottom: 4, left: 2 }}>
          <YAxis hide domain={[Math.min(...vals) * 0.9, Math.max(...vals) * 1.1]} />
          <ReferenceLine y={target} stroke="var(--viz-ref)" strokeDasharray="3 3" />
          <Tooltip cursor={false} content={({ active, payload }) => {
            const p = payload?.[0]?.payload as { week: string; v: number; games: number } | undefined;
            if (!active || !p) return null;
            return <div className={TIP}><p className="text-[#A1A1AA]">week of {DAY(p.week)} · {p.games} games</p>
              <p className="text-[#FAFAFA]">{fmt(p.v)}</p></div>;
          }} />
          <Line dataKey="v" type="monotone" stroke="#F59E0B" strokeWidth={1.5} isAnimationActive={false}
                dot={false} activeDot={{ r: 3, fill: "#F59E0B", stroke: "var(--viz-gap)", strokeWidth: 2 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function TargetRow({ r, s, games }: { r: Row; s: ChessSummary; games: number }) {
  const base = s.process.baseline, tgt = s.process.target;
  const span = T(tgt.date) - T(base.date);
  const elapsed = Math.min(1, Math.max(0, (Date.now() - T(base.date)) / span));
  const expected = r.base + (r.target - r.base) * elapsed;            // where the plan expects you today
  const frac = r.now == null || r.target === r.base ? null : (r.now - r.base) / (r.target - r.base);
  const onTrack = r.now == null ? null : r.lower ? r.now <= expected + 1e-9 : r.now >= expected - 1e-9;
  const few = games < 10;
  const verdict = r.now == null ? "—" : few ? "few games yet" : onTrack ? "on track" : "behind";
  const tone = r.now == null || few ? "text-[#71717A]" : onTrack ? "text-emerald-400" : "text-rose-400";
  const fill = frac == null ? 0 : Math.min(1, Math.max(0, frac));
  return (
    <div className="px-4 py-3.5 space-y-2">
      <div className="flex items-start gap-3">
        <div className="flex-1 min-w-0">
          <p className="text-sm font-medium">{r.label}</p>
          <p className="text-xs text-[#71717A]">from {r.fmt(r.base)} · aim {r.fmt(r.target)} by {DAY(tgt.date)}</p>
        </div>
        <Spark s={s} k={r.key} target={r.target} fmt={r.fmt} />
        <div className="text-right shrink-0 w-20">
          <p className="text-lg font-semibold tabular-nums leading-tight">{r.now == null ? "—" : r.fmt(r.now)}
            {r.unit && <span className="text-xs font-normal text-[#71717A] ml-1">{r.unit}</span>}</p>
          <p className={`text-[11px] ${tone}`}>{verdict}</p>
        </div>
      </div>
      {/* the way from where you started (left) to the target (right); the tick is where the plan expects you today */}
      <div className="relative h-1.5 rounded-full bg-[#18181B]"
           title={`${Math.round(fill * 100)}% of the way · expected today: ${r.fmt(expected)}`}>
        <div className={`absolute inset-y-0 left-0 rounded-full ${few || onTrack == null ? "bg-[#52525B]" : onTrack ? "bg-emerald-400" : "bg-rose-400"}`}
             style={{ width: `${fill * 100}%` }} />
        <div className="absolute -top-0.5 -bottom-0.5 w-0.5 bg-[#A1A1AA]" style={{ left: `calc(${elapsed * 100}% - 1px)` }} />
      </div>
    </div>
  );
}

function Scorecard({ s }: { s: ChessSummary }) {
  const p = s.process, r = p.recent, b = p.baseline, t = p.target;
  if (!r.games) {
    return (
      <Block title="Against the plan">
        <Empty>No analysed games yet{p.backlog ? ` — ${p.backlog} waiting` : ""}.</Empty>
      </Block>
    );
  }
  const rows: Row[] = [
    { label: "Blunders a game", key: "blunders", now: r.blunders, base: b.blunders, target: t.blunders, lower: true, fmt: (x) => x.toFixed(1) },
    { label: "Their blunders punished", key: "punish", now: r.punish, base: b.punish, target: t.punish, lower: false, fmt: (x) => pct(x) },
    { label: "Clock left when you lose", key: "clock", now: r.clock, base: b.clock, target: t.clock, lower: true, fmt: (x) => clock(x * 60), unit: "min" },
  ];
  return (
    <Block title="Against the plan"
           note={`Your last ${r.games} analysed 10|0 games. The tick on each bar is where the plan expects you today.${p.backlog ? ` ${p.backlog} games still to analyse.` : ""}`}>
      <Panel className="divide-y divide-[#18181B]">
        {rows.map((row) => <TargetRow key={row.key} r={row} s={s} games={r.games} />)}
      </Panel>
    </Block>
  );
}

function delta(now?: number | null, before?: number | null, fmt = (x: number) => x.toFixed(2)) {
  if (now == null || before == null) return undefined;
  if (Math.abs(now - before) < 0.005) return `same as the ${"30"} before`;
  return <span className={now < before ? "text-emerald-400" : "text-rose-400"}>{now < before ? "↓" : "↑"} from {fmt(before)}</span>;
}

/** Horizontal bars: value / max, with the reading and n at the end. */
function Bars({ rows, fmt, max, worse }: {
  rows: { label: string; v: number | null | undefined; n: number; ref?: boolean }[];
  fmt: (x: number) => string; max: number; worse?: (v: number) => boolean;
}) {
  return (
    <Panel className="p-4 space-y-3">
      {rows.map((r) => (
        <div key={r.label}>
          <div className="flex items-baseline justify-between text-xs mb-1">
            <span className="text-[#A1A1AA]">{r.label}</span>
            <span className="tabular-nums">
              <span className={r.v != null && worse?.(r.v) ? "text-rose-400" : "text-[#FAFAFA]"}>{r.v == null ? "—" : fmt(r.v)}</span>
              <span className={`ml-2 ${r.n < 10 ? "text-[#52525B]" : "text-[#71717A]"}`}>{r.n} game{r.n === 1 ? "" : "s"}{r.n < 10 ? " · few" : ""}</span>
            </span>
          </div>
          <div className="h-1.5 rounded-full bg-[#18181B]">
            <div className={`h-full rounded-full ${r.v != null && worse?.(r.v) ? "bg-rose-400" : r.ref ? "bg-[#A1A1AA]" : "bg-[#52525B]"}`}
                 style={{ width: `${r.v == null || !max ? 0 : Math.max(2, (r.v / max) * 100)}%` }} />
          </div>
        </div>
      ))}
    </Panel>
  );
}

export function ChessProgress() {
  const router = useRouter();
  const { data: s, isLoading, error } = useQuery({ queryKey: ["chess-summary"], queryFn: chessApi.summary, staleTime: 60_000 });
  const { data: gs } = useQuery({ queryKey: ["chess-gate-stats"], queryFn: chessApi.gateStats, staleTime: 60_000 });

  const header = (
    <PageHeader back={{ href: "/", label: "Today" }} title="Chess" subtitle="How the process is going"
                right={<ActionButton icon={ShieldCheck} onClick={() => router.push("/chess/gate")}>Before you play</ActionButton>}
                tabs={<ChessTabs active="/chess/progress" />} />
  );
  if (isLoading) return <>{header}<Skeleton h={420} /></>;
  if (error || !s) return <>{header}<Empty>Chess isn&apos;t answering ({String(error)}).</Empty></>;

  const p = s.process, r = p.recent, b = p.before;
  const flags = Object.entries(p.flags).sort((x, y) => y[1] - x[1]);
  const sess = s.by_session.filter((g) => g.games > 0);
  const first = sess.find((g) => g.key === "first")?.blunders ?? null;
  const chainFirst = s.chains.rows.find((c) => c.key === "first")?.score ?? null;

  return (
    <>
      {header}
      <div className="space-y-8">
        <Scorecard s={s} />

        {r.games > 0 && (
          <Block title="The rest of the picture" note={b.games ? `vs the ${b.games} games before` : undefined}>
            <Stats cols={4}>
              <Stat label="Mistakes a game" value={r.mistakes?.toFixed(1) ?? "—"} sub={delta(r.mistakes, b.mistakes, (x) => x.toFixed(1))} />
              <Stat label="Missed mates" value={r.missed_mates?.toFixed(2) ?? "—"} unit="/ game" sub={delta(r.missed_mates, b.missed_mates)} />
              <Stat label="Fast blunders" value={r.fast_blunders?.toFixed(2) ?? "—"} unit="/ game" sub={delta(r.fast_blunders, b.fast_blunders) ?? "in < 5 s"} />
              <Stat label="Losses on one blunder" value={pct(r.decisive_losses)} sub={delta(r.decisive_losses, b.decisive_losses, pct) ?? "even → lost in one move"} />
            </Stats>
          </Block>
        )}

        {flags.length > 0 && (
          <Block title="Where your games go wrong" note={`How many of your last ${r.games} games showed each habit.`}>
            <Bars rows={flags.map(([k, n]) => ({ label: FLAG_LABEL[k] ?? k, v: n, n: r.games }))}
                  fmt={(x) => `${x}`} max={r.games} />
          </Block>
        )}

        {sess.length > 0 && (
          <Block title="The cost of one more game" note="Blunders a game by its place in the session (games ≤ 15 min apart).">
            <Bars rows={sess.map((g) => ({ label: g.label, v: g.blunders, n: g.games, ref: g.key === "first" }))}
                  fmt={(x) => x.toFixed(1)} max={Math.max(...sess.map((g) => g.blunders ?? 0), 1)}
                  worse={(v) => first != null && v > first + 0.3} />
          </Block>
        )}

        <Block title="Results when you keep playing"
               note={`Score, your last ${s.chains.rows.reduce((n, c) => n + c.games, 0)} rated games. ${s.chains.long_sessions} sessions of 4+ games (longest ${s.chains.longest})${s.chains.long_session_change != null ? `: ${s.chains.long_session_change > 0 ? "+" : ""}${s.chains.long_session_change} rating each` : ""}.`}>
          <Bars rows={s.chains.rows.map((c) => ({ label: CHAIN_LABEL[c.key], v: c.score, n: c.games, ref: c.key === "first" }))}
                fmt={pct} max={1} worse={(v) => chainFirst != null && v < chainFirst - 0.08} />
        </Block>

        {gs && gs.checks > 0 && (
          <Block title="Before you play" note="Every pre-game check, and what you did after it.">
            <Stats cols={4}>
              <Stat label="Checks" value={gs.checks} sub={`${gs.stops} said stop`} />
              <Stat label="Played after a stop" value={gs.played_after_stop} sub={gs.stops ? pct(gs.played_after_stop / gs.stops) : "—"} />
              <Stat label="Bored" value={gs.by_reason.bored.checks} sub={`played ${gs.by_reason.bored.played}, won ${gs.by_reason.bored.won}`} />
              <Stat label="Tilted" value={gs.by_reason.tilted.checks} sub={`played ${gs.by_reason.tilted.played}, won ${gs.by_reason.tilted.won}`} />
            </Stats>
          </Block>
        )}

        {s.screen_swap && s.screen_swap.distracting_now != null && (
          <Block title="Screen time → chess" note="Distracting phone minutes a day, last 7 days vs the 30 before the plan.">
            <Stats cols={3}>
              <Stat label="Distracting now" value={s.screen_swap.distracting_now} unit="min/day" href="/health/screen" sub={`${s.screen_swap.days_now} days logged`} />
              <Stat label="Before the plan" value={s.screen_swap.distracting_before ?? "—"} unit="min/day" sub={`${s.screen_swap.days_before} days logged`} />
              <Stat label="Chess" value={s.screen_swap.chess_per_day} unit="min/day" sub="games played" />
            </Stats>
          </Block>
        )}
      </div>
    </>
  );
}
