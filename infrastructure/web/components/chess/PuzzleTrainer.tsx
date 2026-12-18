"use client";

// The puzzle trainer — port of ~/Desktop/chess/trainer.html (the :8765 prototype) onto the Daybook kit.
// Solve: one attempt, auto-queen; Hint marks the answer "with hint"; a wrong answer comes back once at the end
// (not recorded again). Then explore: the explanation blocks, the lines (best / your game / your try), any move,
// and an eval for every position — the start from the stored analysis, the rest from Stockfish in this browser.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Chess, type Square } from "chess.js";
import { ChevronFirst, ChevronLast, ChevronLeft, ChevronRight } from "lucide-react";
import { Block, Chip, Empty, PageHeader, Panel, Skeleton, Stat, Stats } from "@/components/ui/kit";
import { Board, type BoardShape } from "@/components/chess/Board";
import { ChessTabs } from "@/components/chess/ChessTabs";
import { browserEngine, type EngineMove } from "@/lib/stockfish";
import { chessApi, pct, type Fact, type Puzzle, type PuzzleKind } from "@/lib/chess-api";

const HINTS: Record<PuzzleKind, string> = {
  missed_punish: "Your opponent just made a mistake. Look for checks, captures and threats: what did their last move leave undefended?",
  missed_mate: "There is a forced mate. Start with checks.",
  hung_material: "Safety first: the natural-looking move loses material. Before moving, ask what they can capture afterwards.",
  other: "Checks, captures, threats, for both sides.",
};
const KIND: Record<PuzzleKind, string> = {
  missed_punish: "punish their mistake", missed_mate: "missed mate", hung_material: "hanging material", other: "positional",
};

type Item = Puzzle & { retry?: boolean };
type Ply = { fen: string; lastMove: [string, string] | null; san: string | null; uci?: string; white?: boolean };
type Cand = { uci: string; san: string; cp: number; mate: number | null; pv: string[] };   // my point of view
type Eval = { fen: string; status: "ok" | "checkmate" | "draw"; mine: boolean; moves: Cand[] };
type FactBlock = { title: string; facts: Fact[]; open: boolean };

const BTN = "text-xs rounded-lg px-3 py-1.5 border border-[#27272A] text-[#A1A1AA] hover:text-[#FAFAFA] disabled:opacity-30 transition-colors";
const BTN_ON = "text-xs rounded-lg px-3 py-1.5 bg-[#F59E0B]/10 border border-[#F59E0B]/30 text-[#F59E0B] hover:bg-[#F59E0B]/20 transition-colors";

const lm = (u?: string | null): [string, string] | null => (u ? [u.slice(0, 2), u.slice(2, 4)] : null);
const arrow = (u: string, brush: string): BoardShape => ({ orig: u.slice(0, 2), dest: u.slice(2, 4), brush });
const colorOf = (c: Chess) => (c.turn() === "w" ? "white" : "black") as "white" | "black";

function dests(c: Chess): Map<string, string[]> {
  const d = new Map<string, string[]>();
  for (const m of c.moves({ verbose: true })) d.set(m.from, [...(d.get(m.from) ?? []), m.to]);
  return d;
}

function promo(c: Chess, orig: string, dest: string): string {
  const p = c.get(orig as Square);
  return p?.type === "p" && (dest[1] === "8" || dest[1] === "1") ? "q" : "";
}

function sanOf(fen: string, uci: string): string {
  try { return new Chess(fen).move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }).san; } catch { return uci; }
}

function lineFrom(fen: string, start: [string, string] | null, ucis: string[]): Ply[] {
  const c = new Chess(fen);
  const out: Ply[] = [{ fen, lastMove: start, san: null }];
  for (const u of ucis) {
    try {
      const m = c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] });
      out.push({ fen: c.fen(), lastMove: lm(u), san: m.san, uci: u, white: m.color === "w" });
    } catch { break; }
  }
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

function fmtEval(cp: number, mate: number | null): string {
  if (mate != null) return `${mate > 0 ? "M" : "−M"}${Math.abs(mate)}`;
  const v = cp / 100;
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}`;
}
const tone = (cp: number) => (cp > 50 ? "text-emerald-400" : cp < -50 ? "text-rose-400" : "text-[#A1A1AA]");

/** Engine lines → my point of view, with SAN. */
function toMine(fen: string, moves: EngineMove[], mine: boolean): Cand[] {
  return moves.map((m) => ({
    uci: m.uci, san: sanOf(fen, m.uci), pv: m.pv,
    cp: mine ? m.cp : -m.cp, mate: m.mate == null ? null : mine ? m.mate : -m.mate,
  }));
}

function device(): string {
  if (typeof navigator === "undefined") return "web";
  return /iPhone|iPad|Android/i.test(navigator.userAgent) ? "phone" : "desktop";
}

export function PuzzleTrainer() {
  const qc = useQueryClient();
  // Read fresh on every visit: answered puzzles have moved to a later day, so this is only what's left.
  // Never refetched mid-session (that would reshuffle the board under you).
  const { data: loaded, isLoading, error } = useQuery({ queryKey: ["chess-puzzle-queue"], queryFn: chessApi.puzzleQueue,
                                                       staleTime: Infinity, gcTime: 0, refetchOnMount: "always",
                                                       refetchOnWindowFocus: false });
  const { data: stats } = useQuery({ queryKey: ["chess-puzzle-stats"], queryFn: chessApi.puzzleStats, staleTime: 30_000 });

  const [queue, setQueue] = useState<Item[]>([]);
  const [idx, setIdx] = useState(0);
  const [hint, setHint] = useState(false);
  const [solved, setSolved] = useState<{ correct: boolean; uci: string | null } | null>(null);
  const [hist, setHist] = useState<Ply[]>([]);
  const [ptr, setPtr] = useState(0);
  const [blocks, setBlocks] = useState<FactBlock[]>([]);
  const [shapes, setShapes] = useState<BoardShape[] | null>(null);   // null = the default for this ply
  const [ev, setEv] = useState<Eval | null>(null);
  const [question, setQuestion] = useState("");
  const started = useRef(0);

  useEffect(() => { if (loaded && !queue.length) setQueue(loaded); }, [loaded, queue.length]);

  const p: Item | undefined = queue[idx];
  const attempt = solved && !solved.correct ? solved.uci : null;

  // a fresh puzzle
  useEffect(() => {
    if (!p) return;
    setHint(false); setSolved(null); setBlocks([]); setShapes(null); setEv(null); setQuestion("");
    setHist([{ fen: p.fen, lastMove: lm(p.last_move_uci), san: null }]); setPtr(0);
    started.current = performance.now();
  }, [p?.id, p?.retry]); // eslint-disable-line react-hooks/exhaustive-deps

  const base: BoardShape[] = useMemo(() => {
    if (!p || !solved) return [];
    const out = [arrow(p.solution[0], "green")];
    if (p.played_uci) out.push(arrow(p.played_uci, "red"));
    if (attempt && attempt !== p.played_uci) out.push(arrow(attempt, "blue"));
    return out;
  }, [p, solved, attempt]);

  const cur = hist[ptr];
  const chess = useMemo(() => (cur ? new Chess(cur.fen) : null), [cur]);

  // eval of the current position (explore only)
  useEffect(() => {
    if (!p || !solved || !cur || !chess) return;
    let live = true;
    const mine = colorOf(chess) === p.my_color;
    if (chess.isCheckmate() || chess.isDraw() || chess.isStalemate()) {
      setEv({ fen: cur.fen, status: chess.isCheckmate() ? "checkmate" : "draw", mine, moves: [] });
      return;
    }
    if (ptr === 0 && p.analysis?.length) {           // the start: Stockfish already scored every move on the Mac
      setEv({ fen: cur.fen, status: "ok", mine: true,
              moves: p.analysis.map((m) => ({ uci: m.uci, san: m.san, cp: m.cp, mate: m.mate, pv: m.pv })) });
      return;
    }
    setEv(null);
    browserEngine().analyse(cur.fen, chess.moves().length)
      .then((r) => { if (live) setEv({ fen: cur.fen, status: "ok", mine, moves: toMine(cur.fen, r.moves, mine) }); })
      .catch(() => {});
    return () => { live = false; };
  }, [cur, chess, ptr, p, solved]);

  const finish = useCallback(async (correct: boolean, uci: string | null) => {
    if (!p || solved) return;
    setSolved({ correct, uci });
    if (!p.retry) {
      chessApi.answer(p.id, { correct, hint, answer_uci: uci, seconds: (performance.now() - started.current) / 1000, device: device() })
        .then(() => {
          qc.invalidateQueries({ queryKey: ["chess-puzzle-stats"] });
          qc.invalidateQueries({ queryKey: ["chess-today"] });
        }).catch(() => {});
      if (!correct) setQueue((q) => [...q, { ...p, retry: true, repeats: p.repeats + (uci === p.played_uci ? 1 : 0) }]);
    }
    const best = sanOf(p.fen, p.solution[0]);
    const bl: FactBlock[] = [];
    if (p.why.position.length) bl.push({ title: "The position before your move", facts: p.why.position, open: false });
    bl.push({ title: `Why ${best} works`, facts: p.why.best, open: correct });
    bl.push({ title: `Why ${p.played_san} (your game move) fails`, facts: p.why.played, open: true });
    setBlocks(bl);
    setHist(lineFrom(p.fen, lm(p.last_move_uci), correct ? p.solution : []));
    setPtr(correct ? 1 : 0);
    const wrong = !correct && uci && uci !== p.played_uci;
    if (wrong) {
      const line = p.analysis?.find((m) => m.uci === uci)?.pv.slice(1) ?? [];
      chessApi.why(p.fen, uci, line)
        .then((facts) => setBlocks((b) => [...b, { title: `Why your move ${sanOf(p.fen, uci)} fails`, facts, open: true }]))
        .catch(() => {});
    }
  }, [p, solved, hint, qc]);

  const onMove = useCallback((orig: string, dest: string) => {
    if (!p || !cur) return;
    const c = new Chess(cur.fen);
    const pr = promo(c, orig, dest);
    const uci = orig + dest + pr;
    if (!solved) { finish(p.accepted.includes(uci), uci); return; }
    let m;
    try { m = c.move({ from: orig, to: dest, promotion: pr || undefined }); } catch { setHist((h) => [...h]); return; }
    setShapes(null);
    if (hist[ptr + 1]?.uci === uci) { setPtr(ptr + 1); return; }
    setHist([...hist.slice(0, ptr + 1), { fen: c.fen(), lastMove: [orig, dest], san: m.san, uci, white: m.color === "w" }]);
    setPtr(ptr + 1);
  }, [p, cur, solved, finish, hist, ptr]);

  const goTo = useCallback((i: number) => { setShapes(null); setPtr(Math.max(0, Math.min(i, hist.length - 1))); }, [hist.length]);
  const next = useCallback(() => setIdx((i) => i + 1), []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === "TEXTAREA" || !solved) return;
      if (e.key === "ArrowLeft") { e.preventDefault(); goTo(ptr - 1); }
      else if (e.key === "ArrowRight") { e.preventDefault(); goTo(ptr + 1); }
      else if (e.key === "Enter") next();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [solved, ptr, goTo, next]);

  const showLine = (ucis: string[]) => { setShapes(null); setHist(lineFrom(p!.fen, lm(p!.last_move_uci), ucis)); setPtr(1); };
  const lineGame = () => {
    const after = new Chess(p!.fen);
    after.move(p!.played_san);
    showLine([p!.played_uci, ...sanToUcis(after.fen(), p!.refutation)]);
  };
  const lineYou = () => {
    const pv = p!.analysis?.find((m) => m.uci === attempt)?.pv;
    if (pv?.length) return showLine(pv);
    const c = new Chess(p!.fen);
    c.move({ from: attempt!.slice(0, 2), to: attempt!.slice(2, 4), promotion: attempt![4] });
    browserEngine().analyse(c.fen(), c.moves().length).then((r) => showLine([attempt!, ...(r.moves[0]?.pv ?? [])])).catch(() => {});
  };

  const askClaude = async () => {
    if (!p) return;
    const f = await chessApi.flag(p.id, question).catch(() => null);
    if (f) setQueue((q) => q.map((x) => (x.id === p.id ? { ...x, flag: f } : x)));
  };

  // ── render ──
  const header = <PageHeader back={{ href: "/", label: "Today" }} title="Chess" subtitle="Puzzles from your own games · spaced repetition"
                             tabs={<ChessTabs active="/chess/puzzles" />} />;
  if (isLoading) return <>{header}<Skeleton h={420} /></>;
  if (error) return <>{header}<Empty>Puzzles aren&apos;t answering ({String(error)}).</Empty></>;

  if (!p) {
    return (
      <>
        {header}
        <div className="space-y-8">
          <Panel className="p-5">
            <p className="text-sm">{queue.length || stats?.done_today ? "Done for today." : "Nothing due today."}</p>
            <p className="text-xs text-[#71717A] mt-1">
              {stats?.done_today ? `${stats.done_today} puzzles today (at most ${stats.daily_max} a day). ` : ""}
              Wrong answers come back tomorrow; right ones in 3, 7, 14, 30, then 90 days.
              {stats && stats.due_all > stats.due ? ` ${stats.due_all - stats.due} more are due — they wait for tomorrow.` : ""}
            </p>
          </Panel>
          {stats && (
            <Stats cols={4}>
              <Stat label="Seen" value={stats.seen} sub={`of ${stats.total}`} />
              <Stat label="Mastered" value={stats.mastered} sub="box 4+" />
              <Stat label="7-day accuracy" value={stats.week_reviews ? pct(stats.week_correct / stats.week_reviews) : "—"}
                    sub={`${stats.week_reviews} answers`} />
              <Stat label="Game move again" value={stats.week_repeated_game_move} sub="this week" />
            </Stats>
          )}
          <Block title="Then" note="20–25 minutes on Lichess, the theme of the week.">
            <Link href="/chess" className="text-xs text-[#A1A1AA] hover:text-[#FAFAFA]">← Back to Chess</Link>
          </Block>
        </div>
      </>
    );
  }

  const boardShapes = shapes ?? (ptr === 0 ? base : []);
  const whiteFirst = p.fen.split(" ")[1] === "w";
  const startFull = Number(p.fen.split(" ")[5]);
  const repeated = solved?.uci != null && solved.uci === p.played_uci;
  const top = ev?.moves[0];
  let rows = ev?.moves.slice(0, 10) ?? [];
  if (ev && ptr === 0 && cur?.fen === p.fen) {
    for (const u of [p.played_uci, attempt]) {
      const m = u && !rows.find((r) => r.uci === u) ? ev.moves.find((r) => r.uci === u) : undefined;
      if (m) rows = [...rows, m];
    }
  }

  return (
    <>
      {header}
      <div className="grid gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
        <div className="space-y-3">
          <div className="flex items-center justify-between text-xs text-[#71717A]">
            <span>
              Puzzle {idx + 1} of {queue.length}{p.retry ? " · retry" : p.box == null ? " · new" : ` · box ${p.box}`}
              {p.leech && <span className="text-rose-400"> · keeps beating you</span>}
            </span>
            {stats && <span>{stats.done_today} done today</span>}
          </div>
          {chess && cur && (
            <Board fen={cur.fen} orientation={p.my_color} turnColor={colorOf(chess)} lastMove={cur.lastMove}
                   check={chess.inCheck()} dests={dests(chess)} onMove={onMove} shapes={boardShapes} />
          )}
          {solved && (
            <div className="flex items-center justify-center gap-2">
              <button className={BTN} disabled={ptr === 0} onClick={() => goTo(0)} aria-label="Start"><ChevronFirst size={14} /></button>
              <button className={BTN} disabled={ptr === 0} onClick={() => goTo(ptr - 1)} aria-label="Back"><ChevronLeft size={14} /></button>
              <button className={BTN} disabled={ptr >= hist.length - 1} onClick={() => goTo(ptr + 1)} aria-label="Forward"><ChevronRight size={14} /></button>
              <button className={BTN} disabled={ptr >= hist.length - 1} onClick={() => goTo(hist.length - 1)} aria-label="End"><ChevronLast size={14} /></button>
            </div>
          )}
        </div>

        <div className="space-y-5">
          <Panel className="p-4 space-y-2">
            <p className="text-sm font-medium">{p.my_color === "white" ? "White" : "Black"} to move: find the best move</p>
            <p className="text-xs text-[#71717A]">
              Your game, {p.game_date}, move {p.move_no} · <a href={p.url} target="_blank" rel="noreferrer" className="hover:text-[#A1A1AA]">open on {p.url.includes("lichess.org") ? "Lichess" : "chess.com"} ↗</a>
            </p>
            <div className="flex flex-wrap gap-1.5">
              <Chip>{KIND[p.kind]}</Chip>
              {p.phase && <Chip>{p.phase}</Chip>}
              {p.repeats > 0 && <Chip accent>game move repeated {p.repeats}×</Chip>}
            </div>
            {!solved && (
              <>
                {hint && <p className="text-xs text-[#A1A1AA] border-l-2 border-[#F59E0B]/50 pl-3 py-1">{HINTS[p.kind]}</p>}
                <div className="flex gap-2 pt-1">
                  {!hint && <button className={BTN} onClick={() => setHint(true)}>Hint</button>}
                  <button className={BTN} onClick={() => finish(false, null)}>Show answer</button>
                </div>
              </>
            )}
          </Panel>

          {solved && (
            <>
              <Panel className="p-4 space-y-2">
                <p className={`text-sm font-medium ${solved.correct ? "text-emerald-400" : "text-rose-400"}`}>
                  {solved.correct ? "✓ Correct" : solved.uci ? "✗ Not quite" : "Answer shown"}
                </p>
                <p className="text-xs text-[#A1A1AA]">
                  In the game you played <b className="text-[#FAFAFA]">{p.played_san}</b>. The engine prefers{" "}
                  <b className="text-[#FAFAFA]">{sanOf(p.fen, p.solution[0])}</b>.
                </p>
                {repeated && (
                  <p className="text-xs text-[#F59E0B] border-l-2 border-[#F59E0B]/50 pl-3 py-1">
                    Same move as in your game ({p.played_san}).{p.repeats + 1 > 1 ? ` That's ${p.repeats + 1} times on this position.` : ""}{" "}
                    This is a habit, not a slip: your eye goes to this move first. Next time, before playing it, ask: what can they take after this?
                  </p>
                )}
                <div className="flex gap-2 pt-1">
                  <button className={BTN_ON} onClick={next}>Next ↵</button>
                </div>
              </Panel>

              <Block title="Why">
                <Panel className="divide-y divide-[#18181B]">
                  {blocks.map((b, bi) => (
                    <details key={bi} open={b.open} className="px-4 py-2.5">
                      <summary className="text-sm cursor-pointer">{b.title}</summary>
                      <ul className="mt-2 space-y-1.5">
                        {b.facts.length ? b.facts.map((f, fi) => (
                          <li key={fi}>
                            <button className="text-left text-xs text-[#A1A1AA] hover:text-[#FAFAFA]"
                                    onClick={() => { setPtr(0); setShapes(f.shapes); }}>{f.t}</button>
                          </li>
                        )) : <li className="text-xs text-[#52525B]">No simple tactical reason: it&apos;s about the position (see the evaluations).</li>}
                      </ul>
                    </details>
                  ))}
                </Panel>
              </Block>

              <Block title="Explore" note="Play any move; ←/→ to step.">
                <div className="flex flex-wrap gap-2 mb-3">
                  <button className={BTN} onClick={() => showLine(p.solution)}>Best line</button>
                  <button className={BTN} onClick={lineGame}>Game line</button>
                  {attempt && attempt !== p.played_uci && <button className={BTN} onClick={lineYou}>Your attempt</button>}
                </div>
                <Panel className="p-3">
                  <div className="flex flex-wrap gap-x-2 gap-y-1 text-xs">
                    <button onClick={() => goTo(0)} className={ptr === 0 ? "text-[#F59E0B]" : "text-[#71717A] hover:text-[#FAFAFA]"}>start</button>
                    {hist.slice(1).map((h, k) => {
                      const ply = k + (whiteFirst ? 0 : 1);
                      const no = startFull + Math.floor(ply / 2);
                      const prefix = h.white ? `${no}.` : k === 0 ? `${no}…` : "";
                      return (
                        <button key={k} onClick={() => goTo(k + 1)}
                                className={ptr === k + 1 ? "text-[#F59E0B]" : "text-[#A1A1AA] hover:text-[#FAFAFA]"}>{prefix}{h.san}</button>
                      );
                    })}
                  </div>
                </Panel>
              </Block>

              <Block title="Engine" note={ev?.status === "ok" ? (ev.mine ? "For you · your move" : "For you · their move") : undefined}>
                <Panel>
                  <div className="px-4 py-3 border-b border-[#18181B] flex items-baseline gap-2">
                    {!ev ? <span className="text-sm text-[#71717A]">Stockfish is thinking…</span>
                      : ev.status !== "ok" ? <span className="text-lg font-semibold">{ev.status === "checkmate" ? (ev.mine ? "Lost" : "Won") : "½"}</span>
                      : top && <span className={`text-lg font-semibold tabular-nums ${tone(top.cp)}`}>{fmtEval(top.cp, top.mate)}</span>}
                  </div>
                  <div className="divide-y divide-[#18181B]">
                    {rows.map((m) => {
                      const atStart = ptr === 0;
                      return (
                        <button key={m.uci} className="w-full flex items-center justify-between px-4 py-2 text-sm hover:bg-[#18181B]"
                                onMouseEnter={() => setShapes([arrow(m.uci, "paleBlue")])} onMouseLeave={() => setShapes(null)}
                                onClick={() => onMove(m.uci.slice(0, 2), m.uci.slice(2, 4))}>
                          <span className="flex items-center gap-1.5">
                            <b className="font-medium">{m.san}</b>
                            {atStart && (m.uci === p.solution[0] || p.accepted.includes(m.uci)) && <span className="text-[10px] text-emerald-400">correct</span>}
                            {atStart && m.uci === p.played_uci && <span className="text-[10px] text-rose-400">your game</span>}
                            {atStart && attempt && m.uci === attempt && attempt !== p.played_uci && <span className="text-[10px] text-sky-400">your try</span>}
                          </span>
                          <span className={`tabular-nums ${tone(m.cp)}`}>{fmtEval(m.cp, m.mate)}</span>
                        </button>
                      );
                    })}
                    {ev && ev.moves.length > rows.length && (
                      <p className="px-4 py-2 text-xs text-[#52525B]">+{ev.moves.length - rows.length} more moves</p>
                    )}
                  </div>
                </Panel>
              </Block>

              <Block title="Ask Claude">
                <Panel className="p-4">
                  {p.flag?.explanation ? (
                    <p className="text-sm text-[#A1A1AA] whitespace-pre-line">{p.flag.explanation}</p>
                  ) : p.flag ? (
                    <p className="text-xs text-[#71717A]">
                      Queued for Claude{p.flag.question ? `: “${p.flag.question}”` : ""}. In Claude Code, say
                      <b className="text-[#A1A1AA]"> explain my flagged puzzles</b>; the answer appears here.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      <p className="text-xs text-[#71717A]">Still not clear why? Ask Claude to explain it in words.</p>
                      <textarea value={question} onChange={(e) => setQuestion(e.target.value)} rows={2}
                                placeholder="Optional: what don't you understand? e.g. why not Bf4?"
                                className="w-full bg-[#18181B] border border-[#27272A] rounded-lg px-3 py-2 text-sm placeholder:text-[#52525B] focus:outline-none focus:border-[#52525B]" />
                      <button className={BTN} onClick={askClaude}>Ask Claude to explain</button>
                    </div>
                  )}
                </Panel>
              </Block>
            </>
          )}
        </div>
      </div>
    </>
  );
}
