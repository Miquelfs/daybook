"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Puzzle as PuzzleIcon, ShieldCheck } from "lucide-react";
import { Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ActionButton, Block, Chip, Empty, Hero, PageHeader, Panel, Skeleton, Stat, Stats } from "@/components/ui/kit";
import { AreaPlan } from "@/components/plan/AreaPlan";
import { ChessTodayBlock } from "@/components/chess/TodayChecklist";
import { chessApi, clock, pct, RESULT_MARK, type ChessGame, type ChessSummary, type ProcessAgg } from "@/lib/chess-api";

const AXIS = { fontSize: 10, fill: "var(--viz-axis)" };
const TOOLTIP_BOX = "rounded-lg border border-[#27272A] bg-[#0D0D0F] px-3 py-2 text-xs";
const T = (d: string) => new Date(`${d}T12:00:00`).getTime();
const SHORT = (t: number) => new Date(t).toLocaleDateString("en-GB", { month: "short", year: "2-digit" });
const DAY = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

const CHAIN_LABEL: Record<string, string> = {
  first: "First game of a session",
  after_win: "Straight after a win or draw",
  after_1_loss: "Straight after 1 loss",
  after_2_losses: "Straight after 2+ losses",
};

// The road: your rating since half a year before the plan, the stepped target to Dec 2027.
function RoadChart({ s }: { s: ChessSummary }) {
  const from = T("2026-06-15");
  const actual = s.series.filter((p) => T(p.date) >= from).map((p) => ({ t: T(p.date), rating: p.rating }));
  const target = s.milestones.map((m) => ({ t: T(m.date), target: m.rating }));
  const ticks = [T("2026-07-01"), T("2027-01-01"), T("2027-04-01"), T("2027-07-01"), T("2027-10-01"), T("2027-12-31")];
  return (
    <div className="h-44 mt-4 -ml-4">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
          <XAxis dataKey="t" type="number" scale="time" domain={[from, T("2027-12-31")]} ticks={ticks}
                 tickFormatter={SHORT} tick={AXIS} axisLine={false} tickLine={false} allowDuplicatedCategory={false} />
          <YAxis domain={[800, 2100]} ticks={[1000, 1200, 1400, 1600, 1800, 2000]} tick={AXIS} axisLine={false}
                 tickLine={false} width={40} />
          <ReferenceLine x={Date.now()} stroke="var(--viz-grid)" />
          <Tooltip content={({ active, payload }) => {
            const p = payload?.[0]?.payload as { t: number; rating?: number; target?: number } | undefined;
            if (!active || !p) return null;
            return (
              <div className={TOOLTIP_BOX}>
                <p className="text-[#A1A1AA]">{new Date(p.t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}</p>
                {p.rating != null && <p className="text-[#FAFAFA]">{p.rating}</p>}
                {p.target != null && <p className="text-[#71717A]">target {p.target}</p>}
              </div>
            );
          }} />
          <Line data={target} dataKey="target" type="stepBefore" stroke="var(--viz-ref)" strokeDasharray="4 4"
                dot={false} isAnimationActive={false} />
          <Line data={actual} dataKey="rating" type="monotone" stroke="#F59E0B" strokeWidth={1.5}
                dot={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function Chains({ s }: { s: ChessSummary }) {
  const c = s.chains;
  const first = c.rows.find((r) => r.key === "first")?.score ?? null;
  return (
    <Block title="When you keep playing"
           note={`Your last ${c.rows.reduce((n, r) => n + r.games, 0)} rated games${c.since ? ` (since ${DAY(c.since)} ${c.since.slice(0, 4)})` : ""}. A session is games ≤ 15 min apart.`}>
      <Panel>
        <div className="divide-y divide-[#18181B]">
          {c.rows.map((r) => {
            const worse = first != null && r.score != null && r.games >= 5 && r.score < first - 0.08;
            return (
              <div key={r.key} className="flex items-center justify-between px-4 py-2.5 text-sm">
                <span className="text-[#A1A1AA]">{CHAIN_LABEL[r.key]}</span>
                <span className="tabular-nums">
                  <span className={worse ? "text-rose-400" : ""}>{pct(r.score)}</span>
                  <span className={`text-xs ml-2 ${r.games < 20 ? "text-[#52525B]" : "text-[#71717A]"}`}>
                    {r.games} game{r.games === 1 ? "" : "s"}{r.games < 20 ? " · few" : ""}
                  </span>
                </span>
              </div>
            );
          })}
        </div>
        <p className="px-4 py-2.5 text-xs text-[#71717A] border-t border-[#18181B]">
          {c.long_sessions} sessions of 4+ games (longest {c.longest}):{" "}
          {c.long_session_change != null ? `${c.long_session_change > 0 ? "+" : ""}${c.long_session_change} rating each on average` : "—"}
          {c.short_session_change != null && ` · 1–2 games: ${c.short_session_change > 0 ? "+" : ""}${c.short_session_change}`}
        </p>
      </Panel>
    </Block>
  );
}

const FLAG_LABEL: Record<string, string> = {
  lost_with_time: "Lost with time on the clock",
  rushed_middlegame: "Rushed the middlegame",
  fast_blunders: "Blunders played fast",
  unpunished: "Their blunder left unpunished",
  pawn_f3: "Early f3", pawn_g4: "Early g4", pawn_f6: "Early …f6", pawn_g5: "Early …g5",
  early_queen: "Early queen",
  not_castled: "Not castled",
};

const num = (x: number | null | undefined, d = 1) => (x == null ? "—" : x.toFixed(d));
const arrowOf = (now?: number | null, before?: number | null, lowerIsBetter = true) => {
  if (now == null || before == null || now === before) return "";
  return (now < before) === lowerIsBetter ? " ↓ better" : " ↑ worse";
};

// D2 — what the engine sees in your games, against the quarter's checkpoint.
function Process({ s }: { s: ChessSummary }) {
  const pr = s.process;
  const r: ProcessAgg = pr.recent, b: ProcessAgg = pr.before, t = pr.target;
  if (!r.games) {
    return (
      <Block title="Your process" note="Engine analysis of your 10|0 games.">
        <Empty>No games analysed yet{pr.backlog ? ` — ${pr.backlog} waiting` : ""}. Run make chess-analyse on the Mac, then make chess-push.</Empty>
      </Block>
    );
  }
  const flags = Object.entries(pr.flags).sort((x, y) => y[1] - x[1]);
  const series = pr.series.filter((w) => w.blunders != null).map((w) => ({ t: T(w.week), blunders: w.blunders }));
  return (
    <Block title="Your process"
           note={`Last ${r.games} analysed 10|0 games${b.games ? ` vs the ${b.games} before` : ""} · target by ${DAY(t.date)} ${t.date.slice(0, 4)}${pr.backlog ? ` · ${pr.backlog} still to analyse` : ""}`}>
      <Stats cols={4}>
        <Stat label="Blunders / game" value={num(r.blunders)} sub={`aim ≤ ${t.blunders}${arrowOf(r.blunders, b.blunders)}`} />
        <Stat label="Punished their blunders" value={pct(r.punish)} sub={`aim ${pct(t.punish)}${arrowOf(r.punish, b.punish, false)}`} />
        <Stat label="Missed mates / game" value={num(r.missed_mates, 2)} sub={b.games ? `was ${num(b.missed_mates, 2)}` : "aim 0"} />
        <Stat label="Losses on one blunder" value={pct(r.decisive_losses)} sub={`fast blunders ${num(r.fast_blunders, 2)}/game`} />
      </Stats>
      {series.length >= 3 && (
        <div className="h-28 mt-3 -ml-4">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={series} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
              <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]} tickFormatter={(x: number) => DAY(new Date(x).toISOString().slice(0, 10))}
                     tick={AXIS} axisLine={false} tickLine={false} />
              <YAxis tick={AXIS} axisLine={false} tickLine={false} width={40} domain={[0, "auto"]} />
              <ReferenceLine y={t.blunders} stroke="var(--viz-ref)" strokeDasharray="4 4" />
              <Tooltip content={({ active, payload }) => {
                const p = payload?.[0]?.payload as { t: number; blunders: number } | undefined;
                if (!active || !p) return null;
                return <div className={TOOLTIP_BOX}><p className="text-[#A1A1AA]">week of {DAY(new Date(p.t).toISOString().slice(0, 10))}</p>
                  <p className="text-[#FAFAFA]">{p.blunders} blunders/game</p></div>;
              }} />
              <Line dataKey="blunders" type="monotone" stroke="#F59E0B" strokeWidth={1.5} dot={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      {flags.length > 0 && (
        <Panel className="mt-3 divide-y divide-[#18181B]">
          {flags.map(([k, n]) => (
            <div key={k} className="flex items-center justify-between px-4 py-2 text-sm">
              <span className="text-[#A1A1AA]">{FLAG_LABEL[k] ?? k}</span>
              <span className="tabular-nums text-[#71717A]">{n} of {r.games}</span>
            </div>
          ))}
        </Panel>
      )}
    </Block>
  );
}

// The "one more game" cost, in blunders.
function BySession({ s }: { s: ChessSummary }) {
  const rows = s.by_session.filter((g) => g.games > 0);
  if (!rows.length) return null;
  const first = rows.find((g) => g.key === "first")?.blunders ?? null;
  return (
    <Block title="Blunders by game in a session" note="Analysed rated games; a session is games ≤ 15 min apart.">
      <Panel className="divide-y divide-[#18181B]">
        {rows.map((g) => {
          const worse = first != null && g.blunders != null && g.games >= 5 && g.blunders > first + 0.3;
          return (
            <div key={g.key} className="flex items-center justify-between px-4 py-2.5 text-sm">
              <span className="text-[#A1A1AA]">{g.label}</span>
              <span className="tabular-nums">
                <span className={worse ? "text-rose-400" : ""}>{num(g.blunders)}</span>
                <span className={`text-xs ml-2 ${g.games < 10 ? "text-[#52525B]" : "text-[#71717A]"}`}>{g.games} game{g.games === 1 ? "" : "s"}{g.games < 10 ? " · few" : ""}</span>
              </span>
            </div>
          );
        })}
      </Panel>
    </Block>
  );
}

function Puzzles({ s }: { s: ChessSummary }) {
  const pz = s.puzzles;
  if (!pz || !pz.total) return null;
  const today = pz.due + pz.new_today;
  return (
    <Block title="Puzzles from your games"
           note={`${pz.seen} of ${pz.total} seen · ${pz.mastered} mastered${pz.week_reviews ? ` · 7-day accuracy ${pct(pz.week_correct / pz.week_reviews)}` : ""}`}
           action={<Link href="/chess/puzzles" className="inline-flex items-center gap-1 text-xs bg-[#F59E0B]/10 border border-[#F59E0B]/30 text-[#F59E0B] hover:bg-[#F59E0B]/20 rounded-lg px-3 py-1.5 transition-colors"><PuzzleIcon size={13} />{today ? "Start" : "Open"}</Link>}>
      <Stats cols={4}>
        <Stat label="Due today" value={pz.due} href="/chess/puzzles" />
        <Stat label="New today" value={pz.new_today} href="/chess/puzzles" />
        <Stat label="Done today" value={pz.done_today} />
        <Stat label="Game move again" value={pz.week_repeated_game_move} sub="this week" />
      </Stats>
    </Block>
  );
}

function GameRow({ g }: { g: ChessGame }) {
  const res = g.result === "win" ? "text-emerald-400" : g.result === "loss" ? "text-rose-400" : "text-[#A1A1AA]";
  const tc = g.time_control === "600" ? "10|0" : g.time_class;
  return (
    <div className="flex items-center gap-3 px-4 py-2.5">
      <span className={`w-2 h-2 rounded-full shrink-0 border border-[#52525B] ${g.my_color === "white" ? "bg-[#FAFAFA]" : "bg-[#18181B]"}`}
            title={`You played ${g.my_color}`} />
      <div className="min-w-0 flex-1">
        <a href={g.url} target="_blank" rel="noreferrer" className="text-sm font-medium hover:text-[#F59E0B] truncate block">
          {g.opp_name ?? "?"} <span className="text-[#71717A] font-normal">{g.opp_rating ?? ""}</span>
        </a>
        <p className="text-xs text-[#71717A] truncate">
          {g.local_date && <Link href={`/day/${g.local_date}`} className="hover:text-[#A1A1AA]">{DAY(g.local_date)}</Link>}
          {" · "}{tc}{g.opening ? ` · ${g.opening}` : ""}{g.result === "loss" && g.my_clock_end != null ? ` · ${clock(g.my_clock_end)} left` : ""}
        </p>
      </div>
      <div className="flex items-center gap-1.5 shrink-0">
        {(g.loss_streak ?? 0) >= 2 && <span className="text-[10px] text-rose-400">after {g.loss_streak} losses</span>}
        {(g.session_pos ?? 1) > 1 && <Chip title="Game in this session">#{g.session_pos}</Chip>}
        <span className={`text-sm tabular-nums w-8 text-right ${res}`}>{RESULT_MARK[g.result]}</span>
      </div>
    </div>
  );
}

export function ChessHome() {
  const router = useRouter();
  const { data: s, isLoading, error } = useQuery({ queryKey: ["chess-summary"], queryFn: chessApi.summary, staleTime: 60_000 });
  const { data: gs } = useQuery({ queryKey: ["chess-gate-stats"], queryFn: chessApi.gateStats, staleTime: 60_000 });

  const r = s?.rating;
  const gap = r?.next && r.rapid != null ? r.next.rating - r.rapid : null;

  return (
    <>
      <PageHeader title="Chess" subtitle={`Road to 2000 · rapid 10|0${s ? ` · ${s.account}` : ""}`}
                  right={<ActionButton icon={ShieldCheck} onClick={() => router.push("/chess/gate")}>Before you play</ActionButton>} />

      {isLoading && <Skeleton h={300} className="mb-8" />}
      {error && <Empty>Chess isn&apos;t answering — is chess.db on the Pi? ({String(error)})</Empty>}

      {s && r && (
        <div className="space-y-8">
          <Hero eyebrow="Rapid rating" value={r.rapid ?? "—"}
                sub={<>
                  {r.delta_7d != null && <span className={r.delta_7d >= 0 ? "text-emerald-400" : "text-rose-400"}>{r.delta_7d >= 0 ? "+" : "−"}{Math.abs(r.delta_7d)} this week · </span>}
                  {r.next ? `${r.next.rating} by ${DAY(r.next.date)} ${r.next.date.slice(0, 4)}${gap != null && gap > 0 ? ` · ${gap} to go` : " · on target"}` : "2000 by the end of 2027"}
                </>}
                right={r.best != null ? <p className="text-xs text-[#71717A] text-right">best<br /><span className="text-[#A1A1AA]">{r.best}</span></p> : undefined}>
            <RoadChart s={s} />
          </Hero>

          <ChessTodayBlock />

          <Stats cols={4}>
            <Stat label="Composure" value={s.composure.current} unit={s.composure.current === 1 ? "day" : "days"}
                  sub={s.composure.why ? `last break: ${s.composure.why}` : `best ${s.composure.best} · no chains`} />
            <Stat label="Clock left · losses" value={clock(s.clock_in_losses.median_s)} unit="min"
                  sub={`median, last ${s.clock_in_losses.games} · aim 1–3`} />
            <Stat label="10|0 · 30 days" value={s.ten_30d.games} unit="games" sub={`score ${pct(s.ten_30d.score)}`} />
            <Stat label="This week" value={s.minutes_this_week} unit="min"
                  sub={s.fast_games_this_week ? <span className="text-rose-400">{s.fast_games_this_week} blitz/bullet</span> : "playing time"} />
          </Stats>

          <Puzzles s={s} />

          <Block title="Theme of the week" note="20–25 minutes of Lichess puzzles on it, accuracy over speed.">
            <Chip href={s.theme.url} accent external>{s.theme.label} ↗</Chip>
          </Block>

          {s.screen_swap && s.screen_swap.distracting_now != null && (
            <Block title="Screen time → chess" note="Distracting phone minutes a day, last 7 days vs the 30 before the plan.">
              <Stats cols={3}>
                <Stat label="Distracting now" value={s.screen_swap.distracting_now} unit="min/day" href="/health/screen"
                      sub={`${s.screen_swap.days_now} days logged`} />
                <Stat label="Before the plan" value={s.screen_swap.distracting_before ?? "—"} unit="min/day"
                      sub={`${s.screen_swap.days_before} days logged`} />
                <Stat label="Chess" value={s.screen_swap.chess_per_day} unit="min/day" sub="games played" />
              </Stats>
            </Block>
          )}

          {gs && gs.checks > 0 && (
            <Block title="Before you play" note="Every pre-game check, and what you did after it.">
              <Stats cols={4}>
                <Stat label="Checks" value={gs.checks} sub={`${gs.stops} said stop`} />
                <Stat label="Played after a stop" value={gs.played_after_stop}
                      sub={gs.stops ? pct(gs.played_after_stop / gs.stops) : "—"} />
                <Stat label="Bored" value={gs.by_reason.bored.checks}
                      sub={`played ${gs.by_reason.bored.played}, won ${gs.by_reason.bored.won}`} />
                <Stat label="Tilted" value={gs.by_reason.tilted.checks}
                      sub={`played ${gs.by_reason.tilted.played}, won ${gs.by_reason.tilted.won}`} />
              </Stats>
            </Block>
          )}

          <Process s={s} />

          <BySession s={s} />

          <Chains s={s} />

          <Block title="Recent games" note={`${s.games_total.toLocaleString()} games stored · ${s.games_ten.toLocaleString()} rated 10|0`}>
            <Panel className="divide-y divide-[#18181B]">
              {s.recent.length ? s.recent.map((g) => <GameRow key={g.url} g={g} />) : <div className="px-4"><Empty>No games yet.</Empty></div>}
            </Panel>
          </Block>

          <AreaPlan area="chess" />
        </div>
      )}
    </>
  );
}
