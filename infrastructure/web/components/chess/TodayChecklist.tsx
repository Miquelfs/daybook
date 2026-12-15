"use client";

// The day's chess checklist (domains/chess/today.py): every item ticks itself from chess.com,
// Lichess and your puzzle answers; only Sunday's two are ticked by hand. `ChessToday` is the full
// block on /chess, `DayChess` the one-line lane on Today.
import { useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChessKnight, Circle } from "lucide-react";
import { Block, Panel } from "@/components/ui/kit";
import { LaneHeader, LaneLink } from "@/components/day/Lane";
import { chessApi, type ChecklistItem, type ChessToday as Today } from "@/lib/chess-api";

export function useChessToday() {
  return useQuery({ queryKey: ["chess-today"], queryFn: chessApi.today, staleTime: 15_000, refetchOnWindowFocus: true });
}

function ItemLink({ i, children }: { i: ChecklistItem; children: React.ReactNode }) {
  const cls = "hover:text-[#F59E0B] transition-colors";
  if (!i.href) return <>{children}</>;
  return i.external
    ? <a href={i.href} target="_blank" rel="noreferrer" className={cls}>{children} ↗</a>
    : <Link href={i.href} className={cls}>{children}</Link>;
}

function Lesson({ url, opp }: { url: string; opp: string | null }) {
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    if (!text.trim()) return;
    setBusy(true);
    try {
      await chessApi.saveLesson(url, text);
      await qc.invalidateQueries({ queryKey: ["chess-today"] });
      setText("");
    } finally { setBusy(false); }
  };
  return (
    <div className="mt-2 space-y-1.5">
      <p className="text-xs text-[#71717A]">
        Lost vs {opp ?? "your opponent"}: where did it turn?{" "}
        <Link href={`/chess/games/${url.replace(/\/$/, "").split("/").pop()}`} className="underline hover:text-[#A1A1AA]">Replay it</Link>
      </p>
      <div className="flex gap-2">
        <input value={text} onChange={(e) => setText(e.target.value)} maxLength={500} onKeyDown={(e) => e.key === "Enter" && save()}
               placeholder="One line, before any engine"
               className="flex-1 min-w-0 bg-[#18181B] border border-[#27272A] rounded-lg px-3 py-1.5 text-sm focus:outline-none focus:border-[#F59E0B]" />
        <button onClick={save} disabled={busy || !text.trim()}
                className="text-xs bg-[#F59E0B]/10 border border-[#F59E0B]/30 text-[#F59E0B] rounded-lg px-3 disabled:opacity-40">Save</button>
      </div>
    </div>
  );
}

function Row({ i }: { i: ChecklistItem }) {
  const qc = useQueryClient();
  const toggle = async () => {
    const next = await chessApi.tick(i.key, !i.done);
    qc.setQueryData(["chess-today"], next);
  };
  const mark = i.done
    ? <Check size={15} className="text-emerald-400" />
    : <Circle size={15} className={i.over ? "text-rose-400" : "text-[#3F3F46]"} />;
  return (
    <div className="px-4 py-2.5">
      <div className="flex items-center gap-3">
        {i.manual ? <button onClick={toggle} aria-label={i.done ? "Untick" : "Tick"} className="shrink-0">{mark}</button>
                  : <span className="shrink-0">{mark}</span>}
        <span className={`text-sm flex-1 min-w-0 ${i.done ? "text-[#71717A]" : ""}`}><ItemLink i={i}>{i.label}</ItemLink></span>
        <span className={`text-xs tabular-nums shrink-0 ${i.over ? "text-rose-400" : "text-[#71717A]"}`}>{i.detail}</span>
      </div>
      {i.missing?.map((m) => <Lesson key={m.url} url={m.url} opp={m.opp_name} />)}
    </div>
  );
}

function streakNote(t: Today) {
  const s = t.streak, m = t.minutes;
  const parts = [`Training streak ${s.current} day${s.current === 1 ? "" : "s"}`];
  if (m.total) parts.unshift(`~${m.total} min of chess today (plan ~${m.plan})`);
  if (s.best > s.current) parts.push(`best ${s.best}`);
  if (s.days > 1) parts.push(`${s.done} of ${s.days} days done`);
  if (!t.connected) parts.push("Lichess not connected (LICHESS_TOKEN in the Pi's .env)");
  return parts.join(" · ");
}

export function ChessTodayBlock() {
  const { data: t } = useChessToday();
  if (!t) return null;
  return (
    <Block title={`Today · ${t.count} of ${t.items.length}`} note={streakNote(t)}>
      <Panel className="divide-y divide-[#18181B]">
        {t.items.map((i) => <Row key={i.key} i={i} />)}
        {t.done && (
          <p className="px-4 py-2.5 text-xs text-emerald-400">
            Done for today — that&apos;s the training. Anything more is extra, not required.
          </p>
        )}
      </Panel>
    </Block>
  );
}

/** Today's lane: one line, the next thing to do. */
export function DayChess() {
  const { data: t } = useChessToday();
  if (!t) return null;
  const next = t.items.find((i) => !i.done);
  return (
    <section>
      <LaneHeader icon={ChessKnight} label="Chess" action={<LaneLink href="/chess">Chess →</LaneLink>} />
      <div className="bg-[#0D0D0F] border border-[#27272A] rounded-2xl px-4 py-3 flex items-center gap-3">
        <span className="text-sm tabular-nums shrink-0">{t.count}/{t.items.length}</span>
        <div className="flex gap-1 shrink-0">
          {t.items.map((i) => (
            <span key={i.key} title={i.label}
                  className={`w-1.5 h-1.5 rounded-full ${i.done ? "bg-emerald-400" : i.over ? "bg-rose-400" : "bg-[#3F3F46]"}`} />
          ))}
        </div>
        <span className="text-xs text-[#A1A1AA] truncate flex-1 min-w-0">
          {next ? <ItemLink i={next}>{next.label} · {next.detail}</ItemLink> : "Done for today"}
        </span>
        {t.streak.current > 0 && <span className="text-xs text-[#71717A] shrink-0">{t.streak.current}d</span>}
      </div>
    </section>
  );
}
