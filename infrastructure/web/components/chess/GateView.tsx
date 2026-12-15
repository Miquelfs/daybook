"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { Empty, Hero, PageHeader, Panel, Pill, Skeleton, Stat, Stats } from "@/components/ui/kit";
import { chessApi, type GateCheck, type GateReason } from "@/lib/chess-api";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const VERDICT: Record<GateCheck["verdict"], string> = { play: "Play", review: "Review first", train: "Puzzles first", stop: "Stop" };
const REASONS: { key: GateReason; label: string }[] = [
  { key: "training", label: "Training" },
  { key: "bored", label: "Bored" },
  { key: "tilted", label: "Tilted" },
];

// The pre-game check (domains/chess/gate.py). Opened by hand or by the iPhone Shortcut when the
// chess.com app opens; reads chess.com right then, says Play / Review first / Stop.
export function GateView() {
  const qc = useQueryClient();
  const [check, setCheck] = useState<GateCheck | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [lesson, setLesson] = useState("");
  const [busy, setBusy] = useState(false);
  const [origin, setOrigin] = useState("");
  const opened = useRef(false);

  async function act(fn: () => Promise<GateCheck>) {
    setBusy(true);
    setErr(null);
    try {
      setCheck(await fn());
      qc.invalidateQueries({ queryKey: ["chess-gate-stats"] });
      qc.invalidateQueries({ queryKey: ["chess-today"] });
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (opened.current) return;   // once per visit (React may run effects twice in dev)
    opened.current = true;
    setOrigin(window.location.origin);
    act(chessApi.openGate);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function saveLesson() {
    if (!check?.state.last || !lesson.trim()) return;
    const id = check.id, reason = check.reason;
    await act(async () => {
      await chessApi.saveLesson(check.state.last!.url, lesson);
      return reason ? chessApi.setReason(id, reason) : chessApi.openGate();
    });
    setLesson("");
  }

  const st = check?.state;
  const last = st?.last;
  const canPlay = check?.verdict === "play" && check.reason === "training";

  return (
    <>
      <PageHeader back={{ href: "/chess", label: "Chess" }} title="Before you play"
                  subtitle="Checks, captures, threats — and one honest answer." />

      {!check && !err && <Skeleton h={220} />}
      {err && <Empty>{err}</Empty>}

      {check && st && (
        <div className="space-y-6">
          <Hero eyebrow={check.reason ? "The check" : "First: why are you playing?"}
                value={check.reason || check.verdict !== "play" ? VERDICT[check.verdict] : "…"}
                sub={check.why}>
            {check.offline && <p className="text-xs text-[#71717A] mt-2">chess.com didn&apos;t answer — judged on the games already synced.</p>}
          </Hero>

          <div className="flex gap-2">
            {REASONS.map((r) => (
              <Pill key={r.key} on={check.reason === r.key}
                    onClick={() => !busy && act(() => chessApi.setReason(check.id, r.key))}>{r.label}</Pill>
            ))}
          </div>

          <Stats cols={3}>
            <Stat label="Games today" value={`${st.games_today} of ${st.budget}`}
                  sub={st.fast_today ? <span className="text-rose-400">{st.fast_today} blitz/bullet</span> : st.budget === 0 ? "Sunday" : "planned"} />
            <Stat label="Losses in a row" value={st.losses_in_row} sub="today" />
            <Stat label="Last game"
                  value={last ? <span className={last.result === "win" ? "text-emerald-400" : last.result === "loss" ? "text-rose-400" : ""}>
                    {last.result === "win" ? "Won" : last.result === "loss" ? "Lost" : "Draw"}</span> : "—"}
                  sub={last ? `${last.opp_name ?? "?"} · ${last.minutes_ago < 90 ? `${last.minutes_ago} min` : last.minutes_ago < 2880 ? `${Math.round(last.minutes_ago / 60)} h` : `${Math.round(last.minutes_ago / 1440)} d`} ago` : undefined} />
          </Stats>

          {check.verdict === "review" && last && (
            <Panel className="p-4 space-y-3">
              <p className="text-sm">Where did the game vs {last.opp_name ?? "your opponent"} turn?</p>
              <p className="text-xs text-[#71717A]">One line, before any engine: the move, and what you didn&apos;t look at.
                {" "}<Link href={`/chess/games/${last.url.replace(/\/$/, "").split("/").pop()}`} className="underline hover:text-[#A1A1AA]">Replay it on the board</Link></p>
              <textarea value={lesson} onChange={(e) => setLesson(e.target.value)} rows={2} maxLength={500}
                        placeholder="Hung the knight on f6 after …Qh4 — didn't check her diagonals"
                        className="w-full bg-[#18181B] border border-[#27272A] rounded-xl px-3 py-2 text-sm focus:outline-none focus:border-[#F59E0B]" />
              <button onClick={saveLesson} disabled={busy || !lesson.trim()}
                      className="text-xs bg-[#F59E0B]/10 border border-[#F59E0B]/30 text-[#F59E0B] hover:bg-[#F59E0B]/20 rounded-lg px-3 py-1.5 disabled:opacity-40">
                Save the lesson
              </button>
            </Panel>
          )}

          {last?.lesson && check.verdict !== "review" && (
            <p className="text-xs text-[#71717A]">Last lesson: <span className="text-[#A1A1AA]">{last.lesson}</span></p>
          )}

          {canPlay && (
            <a href="https://www.chess.com/play/online"
               className="block text-center text-sm bg-[#F59E0B]/10 border border-[#F59E0B]/30 text-[#F59E0B] hover:bg-[#F59E0B]/20 rounded-xl px-4 py-3">
              Open chess.com · 10|0
            </a>
          )}
          {check.verdict === "train" && st.tactics && (
            <Panel className="p-4 space-y-3">
              <p className="text-sm">{st.tactics.n} of {st.tactics.target} Lichess puzzles today
                {st.tactics.n > 0 && <span className="text-[#71717A]"> · {st.tactics.on_theme} on {st.theme.label}</span>}</p>
              <div className="flex flex-wrap gap-2">
                <a href={st.theme.url} target="_blank" rel="noreferrer"
                   className="text-xs bg-[#F59E0B]/10 border border-[#F59E0B]/30 text-[#F59E0B] hover:bg-[#F59E0B]/20 rounded-lg px-3 py-1.5">
                  {st.theme.label} on Lichess ↗
                </a>
                <button onClick={() => !busy && act(() => check.reason ? chessApi.setReason(check.id, check.reason) : chessApi.openGate())}
                        disabled={busy} className="text-xs border border-[#27272A] text-[#A1A1AA] hover:text-[#FAFAFA] rounded-lg px-3 py-1.5 disabled:opacity-40">
                  Done — check again
                </button>
              </div>
            </Panel>
          )}
          {check.verdict === "stop" && (
            <a href={st.theme.url} target="_blank" rel="noreferrer"
               className="block text-center text-sm border border-[#27272A] text-[#A1A1AA] hover:text-[#FAFAFA] rounded-xl px-4 py-3">
              Puzzles instead: {st.theme.label} on Lichess ↗
            </a>
          )}

          <details className="text-xs text-[#71717A]">
            <summary className="cursor-pointer uppercase tracking-widest text-[#52525B]">Open this when chess.com opens</summary>
            <div className="mt-2 space-y-1.5">
              <p>iPhone Shortcuts → Automation → New → App → <b>Chess.com</b> → Is Opened → Run Immediately. Actions:</p>
              <p>1. <i>Get Contents of URL</i>: <code className="text-[#A1A1AA] break-all">{API}/chess/gate/pass</code></p>
              <p>2. <i>If</i> Contents of URL <i>is not</i> <code className="text-[#A1A1AA]">go</code> → <i>Open URL</i>{" "}
                <code className="text-[#A1A1AA] break-all">{origin}/chess/gate</code></p>
              <p>After a Play for training, chess.com opens freely for 3 minutes — so the button above doesn&apos;t bring you back here.</p>
            </div>
          </details>
        </div>
      )}
    </>
  );
}
