"use client";

// One game's review (domains/chess/review.py). The protocol (TRAINING_PLAN §4): after a loss, one line on
// where it turned BEFORE the engine — so the engine stays folded until that line is written (or skipped).
// The position before each of your moves carries its verdict: red = what you played, green = better.
import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Chess } from "chess.js";
import { ChevronFirst, ChevronLast, ChevronLeft, ChevronRight, Cpu } from "lucide-react";
import { Bar, BarChart, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ActionButton, Block, Chip, Empty, PageHeader, Panel, Skeleton, Stat, Stats } from "@/components/ui/kit";
import { Board, type BoardShape } from "@/components/chess/Board";
import { chessApi, clock, pct, tcLabel, type Fact, type GameReview as Review, type Moment, type ReviewMove } from "@/lib/chess-api";

const AXIS = { fontSize: 10, fill: "var(--viz-axis)" };
const TIP = "rounded-lg border border-[#27272A] bg-[#0D0D0F] px-3 py-2 text-xs";
const BTN = "text-xs rounded-lg px-3 py-1.5 border border-[#27272A] text-[#A1A1AA] hover:text-[#FAFAFA] disabled:opacity-30 transition-colors";
const RESULT = { win: "Won", loss: "Lost", draw: "Drew" } as const;
const MARK: Record<string, string> = { blunder: "??", mistake: "?", inaccuracy: "?!" };
const MOMENT: Record<Moment["kind"], string> = {
  blunder: "Blunder", mistake: "Mistake", punished: "Their blunder — punished", missed: "Their blunder — missed",
};
const FLAG: Record<string, string> = {
  lost_with_time: "Lost with time on the clock", rushed_middlegame: "Rushed the middlegame", fast_blunders: "Blunders played fast",
  unpunished: "Their blunders left unpunished", opening_habits: "Opening habits",
};

const bad = (m: ReviewMove) => m.label === "blunder" || m.label === "mistake";
const arrow = (u: string, brush: string): BoardShape => ({ orig: u.slice(0, 2), dest: u.slice(2, 4), brush });
const DAY = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });

type Ply = { fen: string; san: string | null; uci: string | null; lastMove: [string, string] | null };

function replay(pgn: string): Ply[] {
  const c = new Chess();
  try { c.loadPgn(pgn); } catch { return []; }
  const hist = c.history({ verbose: true });
  const out: Ply[] = [{ fen: hist[0]?.before ?? c.fen(), san: null, uci: null, lastMove: null }];
  for (const m of hist) out.push({ fen: m.after, san: m.san, uci: m.from + m.to + (m.promotion ?? ""), lastMove: [m.from, m.to] });
  return out;
}

function sanToUcis(fen: string, line: string | null): string[] {
  const c = new Chess(fen);
  const out: string[] = [];
  for (const s of (line ?? "").split(/\s+/).filter(Boolean)) {
    try { const m = c.move(s); out.push(m.from + m.to + (m.promotion ?? "")); } catch { break; }
  }
  return out;
}

/** The analysis job: start it, show where it is. */
function Analyse({ r, onStart }: { r: Review; onStart: () => void }) {
  const j = r.job;
  if (j?.state === "running") {
    const frac = j.stage === "engine" && j.total ? j.done / j.total : null;
    return (
      <Panel className="p-4 space-y-2">
        <p className="text-sm">{j.stage === "engine" ? "Stockfish is going through the game…" : "Turning your mistakes into puzzles…"}</p>
        <div className="h-1.5 rounded-full bg-[#18181B] overflow-hidden">
          <div className={`h-full bg-[#F59E0B] transition-all ${frac == null ? "w-1/3 animate-pulse" : ""}`}
               style={frac != null ? { width: `${Math.max(4, frac * 100)}%` } : undefined} />
        </div>
        <p className="text-xs text-[#71717A]">{frac != null ? `${j.done} of ${j.total} positions` : "a minute or two"} · you can leave this page</p>
      </Panel>
    );
  }
  return (
    <Panel className="p-4 flex items-center justify-between gap-4">
      <div>
        <p className="text-sm">{j?.state === "failed" ? "The analysis didn't finish" : "Not analysed yet"}</p>
        <p className="text-xs text-[#71717A]">
          {j?.state === "failed" ? j.error : "Stockfish on the Pi, a few minutes. New 10|0 games are also done within the hour."}
        </p>
      </div>
      <ActionButton icon={Cpu} onClick={onStart}>Analyse now</ActionButton>
    </Panel>
  );
}

function LessonFirst({ r, onDone, onSkip }: { r: Review; onDone: () => void; onSkip: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    if (!text.trim()) return;
    setBusy(true);
    try { await chessApi.saveLesson(r.game.url, text); onDone(); } finally { setBusy(false); }
  };
  return (
    <Panel className="p-4 space-y-3">
      <p className="text-sm">Before the engine: where did it turn?</p>
      <p className="text-xs text-[#71717A]">Step through the game on the board. One line: the move, and what you didn&apos;t look at.</p>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} maxLength={500}
                placeholder="Hung the knight on f6 after …Qh4 — didn't check her diagonals"
                className="w-full bg-[#18181B] border border-[#27272A] rounded-xl px-3 py-2 text-sm focus:outline-none focus:border-[#F59E0B]" />
      <div className="flex gap-2">
        <button onClick={save} disabled={busy || !text.trim()}
                className="text-xs bg-[#F59E0B]/10 border border-[#F59E0B]/30 text-[#F59E0B] hover:bg-[#F59E0B]/20 rounded-lg px-3 py-1.5 disabled:opacity-40">
          Save, then show the engine
        </button>
        <button onClick={onSkip} className={BTN}>Show the engine anyway</button>
      </div>
    </Panel>
  );
}

/** Expected score from your side, move by move. Click to jump. */
function EvalChart({ r, idx, go }: { r: Review; idx: number; go: (i: number) => void }) {
  const marks = useMemo(() => {
    const m = new Map<number, Moment>();
    for (const x of r.moments) if (!m.has(x.ply) || x.kind === "blunder") m.set(x.ply, x);
    return m;
  }, [r.moments]);
  const data = r.curve.map((p) => ({ ply: p.ply, score: Math.round(p.score * 100), mark: marks.get(p.ply) }));
  return (
    <div className="h-40 -ml-4 cursor-pointer">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
                   onClick={(e) => { if (e?.activeLabel != null) go(Number(e.activeLabel)); }}>
          <XAxis dataKey="ply" type="number" domain={[0, "dataMax"]} tick={AXIS} axisLine={false} tickLine={false}
                 tickFormatter={(p: number) => String(Math.floor(p / 2) + 1)} />
          <YAxis domain={[0, 100]} ticks={[0, 50, 100]} tick={AXIS} axisLine={false} tickLine={false} width={40}
                 tickFormatter={(v: number) => `${v}%`} />
          <ReferenceLine y={50} stroke="var(--viz-grid)" />
          <ReferenceLine x={idx} stroke="var(--viz-ref)" />
          <Tooltip content={({ active, payload }) => {
            const p = payload?.[0]?.payload as { ply: number; score: number; mark?: Moment } | undefined;
            if (!active || !p) return null;
            return (
              <div className={TIP}>
                <p className="text-[#A1A1AA]">{p.ply === 0 ? "Start" : `After ${Math.ceil(p.ply / 2)}${p.ply % 2 ? "." : "…"}`}</p>
                <p className="text-[#FAFAFA]">{p.score}% expected score</p>
                {p.mark && <p className={p.mark.kind === "blunder" || p.mark.kind === "mistake" ? "text-rose-400" : "text-[#A1A1AA]"}>
                  {MOMENT[p.mark.kind]}: {p.mark.san}</p>}
              </div>
            );
          }} />
          <Line dataKey="score" type="monotone" stroke="#F59E0B" strokeWidth={1.5} isAnimationActive={false}
                dot={(props: { cx?: number; cy?: number; payload?: { mark?: Moment; ply: number } }) => {
                  const { cx, cy, payload } = props;
                  const k = payload?.mark?.kind;
                  if (cx == null || cy == null || !k) return <g key={`d${payload?.ply}`} />;
                  const mine = k === "blunder" || k === "mistake";
                  return <circle key={`d${payload!.ply}`} cx={cx} cy={cy} r={k === "blunder" ? 4.5 : 3.5}
                                 fill={k === "blunder" ? "#FB7185" : "var(--viz-gap)"} stroke={mine ? "#FB7185" : "var(--viz-ref)"}
                                 strokeWidth={2} />;
                }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Seconds spent on each of your moves; blunders in rose. */
function ClockChart({ moves, idx, go }: { moves: ReviewMove[]; idx: number; go: (i: number) => void }) {
  const data = moves.filter((m) => m.think_time != null).map((m) => ({ ply: m.ply, s: m.think_time!, label: m.label, san: m.played_san, no: m.move_no }));
  if (data.length < 3) return null;
  return (
    <div className="h-24 -ml-4 cursor-pointer">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }} barCategoryGap={2}
                  onClick={(e) => { if (e?.activeLabel != null) go(Number(e.activeLabel) - 1); }}>
          <XAxis dataKey="ply" hide />
          <YAxis tick={AXIS} axisLine={false} tickLine={false} width={40} tickFormatter={(v: number) => `${v}s`} />
          <ReferenceLine y={15} stroke="var(--viz-grid)" strokeDasharray="3 3" />
          <Tooltip cursor={{ fill: "var(--viz-grid)" }} content={({ active, payload }) => {
            const p = payload?.[0]?.payload as { s: number; label: string; san: string; no: number } | undefined;
            if (!active || !p) return null;
            return <div className={TIP}><p className="text-[#A1A1AA]">{p.no}. {p.san}{MARK[p.label] ?? ""}</p>
              <p className="text-[#FAFAFA]">{p.s.toFixed(0)} s</p></div>;
          }} />
          <Bar dataKey="s" radius={[2, 2, 0, 0]} isAnimationActive={false}>
            {data.map((d) => (
              <Cell key={d.ply} fill={d.label === "blunder" || d.label === "mistake" ? "#FB7185"
                : d.ply - 1 === idx ? "#F59E0B" : "var(--viz-alt)"} fillOpacity={d.label === "ok" || d.label === "inaccuracy" ? 0.55 : 1} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function GameReview({ id }: { id: string }) {
  const qc = useQueryClient();
  const { data: r, error, isLoading } = useQuery({
    queryKey: ["chess-review", id], queryFn: () => chessApi.review(id),
    refetchInterval: (q) => (q.state.data?.job?.state === "running" ? 3000 : false),
  });
  const [idx, setIdx] = useState(0);
  const [skip, setSkip] = useState(false);
  const [facts, setFacts] = useState<{ ply: number; facts: Fact[] } | null>(null);
  const [shapes, setShapes] = useState<BoardShape[] | null>(null);

  const plies = useMemo(() => (r ? replay(r.game.pgn) : []), [r?.game.pgn]); // eslint-disable-line react-hooks/exhaustive-deps
  const byPly = useMemo(() => new Map((r?.moves ?? []).map((m) => [m.ply, m])), [r?.moves]);

  const go = useCallback((i: number) => { setShapes(null); setIdx(Math.max(0, Math.min(i, plies.length - 1))); }, [plies.length]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (["TEXTAREA", "INPUT"].includes((e.target as HTMLElement)?.tagName)) return;
      if (e.key === "ArrowLeft") { e.preventDefault(); go(idx - 1); }
      if (e.key === "ArrowRight") { e.preventDefault(); go(idx + 1); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [idx, go]);

  const engineOn = !!r?.analysed && (skip || !!r.lesson || r.game.result !== "loss" || r.game.site === "lichess");
  const nextMine = engineOn ? byPly.get(idx + 1) : undefined;     // the move about to be played, if it's yours
  const flagged = nextMine && (nextMine.label === "blunder" || nextMine.label === "mistake" || nextMine.opp_blundered);

  // why the flagged move fails (explain.py on the Pi)
  useEffect(() => {
    if (!flagged || !nextMine || nextMine.label === "ok" || facts?.ply === nextMine.ply) return;
    const after = new Chess(nextMine.fen);
    try { after.move(nextMine.played_san); } catch { return; }
    chessApi.why(nextMine.fen, nextMine.played_uci, sanToUcis(after.fen(), nextMine.reply_line))
      .then((f) => setFacts({ ply: nextMine.ply, facts: f })).catch(() => {});
  }, [flagged, nextMine, facts?.ply]);

  const start = async () => {
    await chessApi.analyse(id).catch(() => {});
    qc.invalidateQueries({ queryKey: ["chess-review", id] });
  };

  const back = { href: "/chess", label: "Chess" };
  if (isLoading) return <><PageHeader back={back} title="Game" /><Skeleton h={480} /></>;
  if (error || !r) return <><PageHeader back={back} title="Game" /><Empty>{String(error ?? "Not found")}</Empty></>;

  const g = r.game;
  const me = g.my_color;
  const cur = plies[idx];
  const turn = cur ? (new Chess(cur.fen).turn() === "w" ? "white" : "black") : "white";
  const boardShapes = shapes ?? (flagged && nextMine
    ? [arrow(nextMine.played_uci, bad(nextMine) ? "red" : nextMine.punished ? "green" : "blue"), ...(nextMine.best_uci && nextMine.best_uci !== nextMine.played_uci ? [arrow(nextMine.best_uci, "green")] : [])]
    : []);
  const tc = tcLabel(g);
  const lichess = g.site === "lichess";
  const m = r.metrics;
  const myMoves = r.moves;
  const doneJob = r.job?.state === "done" && r.job.finished;

  return (
    <>
      <PageHeader back={back}
                  title={`${RESULT[g.result]} vs ${g.opp_name ?? "?"}${g.opp_rating ? ` (${g.opp_rating})` : ""}`}
                  subtitle={[lichess && "Lichess", g.local_date && DAY(g.local_date), tc, g.opening, `you ${me}${g.my_rating ? ` ${g.my_rating}` : ""}`].filter(Boolean).join(" · ")}
                  right={<div className="flex gap-1">
                    {r.prev && <Link href={`/chess/games/${r.prev}`} className={BTN} aria-label="Older game"><ChevronLeft size={14} /></Link>}
                    {r.next && <Link href={`/chess/games/${r.next}`} className={BTN} aria-label="Newer game"><ChevronRight size={14} /></Link>}
                  </div>} />

      <div className="space-y-8">
      <div className="grid gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
        <div className="space-y-3">
          {cur && <Board fen={cur.fen} orientation={me} turnColor={turn} lastMove={cur.lastMove} dests={null}
                         onMove={() => {}} shapes={boardShapes} check={new Chess(cur.fen).inCheck()} />}
          <div className="flex items-center justify-center gap-2">
            <button className={BTN} disabled={idx === 0} onClick={() => go(0)} aria-label="Start"><ChevronFirst size={14} /></button>
            <button className={BTN} disabled={idx === 0} onClick={() => go(idx - 1)} aria-label="Back"><ChevronLeft size={14} /></button>
            <span className="text-xs text-[#71717A] tabular-nums w-16 text-center">{idx === 0 ? "start" : `${Math.ceil(idx / 2)}${idx % 2 ? "." : "…"} ${cur?.san ?? ""}`}</span>
            <button className={BTN} disabled={idx >= plies.length - 1} onClick={() => go(idx + 1)} aria-label="Forward"><ChevronRight size={14} /></button>
            <button className={BTN} disabled={idx >= plies.length - 1} onClick={() => go(plies.length - 1)} aria-label="End"><ChevronLast size={14} /></button>
          </div>
          {engineOn && r.curve.length > 2 && <EvalChart r={r} idx={idx} go={go} />}
        </div>

        <div className="space-y-5">
          {!r.analysed && <Analyse r={r} onStart={start} />}
          {r.analysed && !engineOn && <LessonFirst r={r} onSkip={() => setSkip(true)}
                                                   onDone={() => qc.invalidateQueries({ queryKey: ["chess-review", id] })} />}
          {r.lesson && <p className="text-xs text-[#71717A]">Your line: <span className="text-[#A1A1AA]">{r.lesson}</span></p>}

          {flagged && nextMine && (
            <Panel className="p-4 space-y-2">
              <p className="text-[10px] uppercase tracking-widest text-[#52525B]">
                {nextMine.opp_blundered ? (nextMine.punished ? "They blundered — you punished it" : "They blundered — you missed it") : `Your move ${nextMine.move_no}`}
              </p>
              <p className="text-sm">
                You played <b className={bad(nextMine) ? "text-rose-400" : nextMine.punished ? "text-emerald-400" : ""}>{nextMine.played_san}{bad(nextMine) ? MARK[nextMine.label] : ""}</b>
                {nextMine.best_line && nextMine.best_uci !== nextMine.played_uci && <> · better <b className="text-emerald-400">{nextMine.best_line.split(" ")[0]}</b></>}
              </p>
              <p className="text-xs text-[#71717A]">
                Expected score {pct((r.curve.find((p) => p.ply === idx)?.score) ?? null)} → {pct((r.curve.find((p) => p.ply === idx + 1)?.score) ?? null)}
                {nextMine.think_time != null && ` · ${Math.round(nextMine.think_time)} s on it`}
                {nextMine.clock_left != null && ` · ${clock(nextMine.clock_left)} left`}
              </p>
              {nextMine.best_line && nextMine.best_uci !== nextMine.played_uci && <p className="text-xs text-[#71717A]">Line: {nextMine.best_line}</p>}
              {facts?.ply === nextMine.ply && facts.facts.length > 0 && (
                <ul className="space-y-1.5 pt-1">
                  {facts.facts.map((f, i) => (
                    <li key={i}><button className="text-left text-xs text-[#A1A1AA] hover:text-[#FAFAFA]"
                                        onClick={() => setShapes(f.shapes)}>{f.t}</button></li>
                  ))}
                </ul>
              )}
              <div className="flex gap-2 pt-1">
                <button className={BTN} onClick={() => go(idx + 1)}>See the move →</button>
              </div>
            </Panel>
          )}

          {engineOn && m && (
            <Stats cols={2}>
              <Stat label="Blunders" value={m.blunders} sub={`${m.mistakes} mistakes · ${m.inaccuracies} inaccuracies`} />
              <Stat label="Their blunders punished" value={`${m.punished} of ${m.opp_blunders}`} sub={m.missed_mates ? `${m.missed_mates} mate missed` : "no mate missed"} />
              <Stat label="Clock at the end" value={clock(g.my_clock_end)} unit="min" sub={g.result === "loss" ? "aim 1–3 in a loss" : undefined} />
              <Stat label="Middlegame moves" value={m.avg_think_mid != null ? Math.round(m.avg_think_mid) : "—"} unit="s each"
                    sub={m.fast_blunders ? <span className="text-rose-400">{m.fast_blunders} blunder{m.fast_blunders > 1 ? "s" : ""} in &lt; 5 s</span> : "aim 15–30 s"} />
            </Stats>
          )}

          {engineOn && r.moments.length > 0 && (
            <Block title="Key moments">
              <Panel className="divide-y divide-[#18181B]">
                {r.moments.map((k) => (
                  <button key={`${k.ply}-${k.kind}`} onClick={() => go(k.ply - 1)}
                          className={`w-full flex items-center gap-3 px-4 py-2 text-left hover:bg-[#18181B] ${idx === k.ply - 1 ? "bg-[#18181B]" : ""}`}>
                    <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${k.kind === "blunder" ? "bg-rose-400" : k.kind === "mistake" ? "border border-rose-400" : k.kind === "punished" ? "bg-emerald-400" : "border border-[#71717A]"}`} />
                    <span className="text-sm flex-1 min-w-0 truncate">{k.move_no}. {k.san}{k.kind === "blunder" || k.kind === "mistake" ? MARK[k.kind] : ""}
                      <span className="text-xs text-[#71717A]"> · {MOMENT[k.kind]}{k.best && k.best !== k.san ? ` · ${k.best}` : ""}</span></span>
                    <span className="text-xs tabular-nums text-[#71717A] shrink-0">{pct(k.before)} → {pct(k.after)}</span>
                  </button>
                ))}
              </Panel>
            </Block>
          )}

          {engineOn && <Block title="Time per move" note="Your moves; rose = mistakes. The dashed line is 15 s.">
            <ClockChart moves={myMoves} idx={idx} go={go} />
          </Block>}

          {engineOn && m && Object.keys(m.rule_flags).length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(m.rule_flags).map(([k, v]) => (
                <Chip key={k}>{FLAG[k] ?? k}{Array.isArray(v) ? `: ${v.join(", ").replaceAll("pawn_", "")}` : ""}</Chip>
              ))}
            </div>
          )}

          {r.puzzles.length > 0 && (
            <Block title={`${r.puzzles.length} puzzle${r.puzzles.length > 1 ? "s" : ""} from this game`}
                   action={<Link href="/chess/puzzles" className="text-xs text-[#71717A] hover:text-[#F59E0B]">Puzzles →</Link>}>
              <div className="flex flex-wrap gap-1.5">
                {r.puzzles.map((p) => (
                  <button key={p.id} onClick={() => go(p.ply - 1)}>
                    <Chip accent={p.box == null}>{p.move_no}. {p.played_san} · {p.box == null ? "new" : `box ${p.box}`}</Chip>
                  </button>
                ))}
              </div>
            </Block>
          )}
          {doneJob && r.puzzles.length === 0 && r.analysed && <p className="text-xs text-[#52525B]">No puzzles from this game: no clear single answer to any mistake.</p>}

          <a href={g.url} target="_blank" rel="noreferrer" className="block text-xs text-[#71717A] hover:text-[#A1A1AA]">Open on {lichess ? "Lichess" : "chess.com"} ↗</a>
        </div>
      </div>

      <Block title="Moves">
        <Panel className="p-3 flex flex-wrap gap-x-2 gap-y-1 text-xs">
          {plies.slice(1).map((p, k) => {
            const ply = k + 1;
            const mv = byPly.get(ply);
            const lab = engineOn && mv ? MARK[mv.label] : undefined;
            return (
              <button key={ply} onClick={() => go(ply)}
                      className={idx === ply ? "text-[#F59E0B]" : lab === "??" ? "text-rose-400" : lab ? "text-[#FAFAFA]" : "text-[#A1A1AA] hover:text-[#FAFAFA]"}>
                {ply % 2 ? `${(ply + 1) / 2}.` : ""}{p.san}{lab ?? ""}
              </button>
            );
          })}
        </Panel>
      </Block>
      </div>
    </>
  );
}
