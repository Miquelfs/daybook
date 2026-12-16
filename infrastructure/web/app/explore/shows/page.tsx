"use client";

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Plus } from "lucide-react";
import { showsApi, watchedSpan, SHOW_TYPES, type Show } from "@/lib/shows-api";
import { Block, Pill, Skeleton, Stat, Stats, Empty } from "@/components/ui/kit";
import { Poster, Stars } from "@/components/shows/ShowForm";
import { ShowSheet } from "@/components/shows/ShowSheet";
import { localISODate } from "@/lib/dates";

function ShowTile({ show: s, onOpen }: { show: Show; onOpen: () => void }) {
  return (
    <button onClick={onOpen} className="text-left group">
      <Poster show={s} className="w-full group-hover:opacity-90 transition-opacity" />
      <p className="text-xs font-medium text-[#FAFAFA] mt-1.5 line-clamp-2 leading-snug">{s.title}</p>
      <div className="flex items-center justify-between gap-1 mt-0.5">
        <span className="text-[10px] text-[#52525B] truncate">{watchedSpan(s, false) ?? "—"}</span>
        {s.rating_mf != null && <Stars value={s.rating_mf} size={9} />}
      </div>
    </button>
  );
}

export default function ShowsPage() {
  const [year, setYear] = useState<string>("all");
  const [type, setType] = useState<string>("all");
  const [sheet, setSheet] = useState<{ show?: Show } | null>(null);

  const { data: shows = [], isLoading } = useQuery({ queryKey: ["shows"], queryFn: () => showsApi.list() });

  const years = useMemo(() => Array.from(
    new Set(shows.map((s) => s.date_watched?.slice(0, 4)).filter(Boolean) as string[]),
  ).sort((a, b) => b.localeCompare(a)), [shows]);

  const inYear = shows.filter((s) => year === "all" || s.date_watched?.slice(0, 4) === year);
  const filtered = inYear.filter((s) => type === "all" || s.type === type);
  const rated = inYear.filter((s) => s.rating_mf != null);
  const avg = rated.length ? rated.reduce((a, s) => a + (s.rating_mf ?? 0), 0) / rated.length : null;
  const favourites = [...rated].sort((a, b) => (b.rating_mf! - a.rating_mf!) || (b.date_watched ?? "").localeCompare(a.date_watched ?? "")).slice(0, 6);
  const count = (t: string) => inYear.filter((s) => s.type === t).length;

  return (
    <main className="max-w-2xl mx-auto px-4 pb-28 pt-8 space-y-8">
      <div>
        <Link href="/explore/databases" className="text-xs text-[#71717A] hover:text-[#A1A1AA] uppercase tracking-widest mb-3 inline-block">
          ← Collections
        </Link>
        <div className="flex items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Films & series</h1>
            <p className="text-sm text-[#71717A] mt-0.5">What you watched, when, and with whom.</p>
          </div>
          <button onClick={() => setSheet({})}
            className="mt-1 inline-flex items-center gap-1 bg-[#F59E0B] hover:bg-[#FBBF24] text-black text-xs font-semibold rounded-lg px-3 py-2 shrink-0">
            <Plus size={14} />Add
          </button>
        </div>
      </div>

      <Stats cols={4}>
        <Stat label="Watched" value={String(inYear.length)} sub={year === "all" ? "all time" : year} />
        <Stat label="Films" value={String(count("movie"))} />
        <Stat label="Series" value={String(count("show"))} />
        <Stat label="Average" value={avg != null ? avg.toFixed(1) : "—"} unit={avg != null ? "★" : undefined} />
      </Stats>

      <div className="space-y-2">
        <div className="flex gap-1.5 overflow-x-auto pb-1">
          {(["all", ...years]).map((y) => (
            <Pill key={y} on={year === y} onClick={() => setYear(y)}>{y === "all" ? "All time" : y}</Pill>
          ))}
        </div>
        <div className="flex gap-1.5 overflow-x-auto pb-1">
          <Pill on={type === "all"} onClick={() => setType("all")}>All</Pill>
          {SHOW_TYPES.map((t) => (
            <Pill key={t.value} on={type === t.value} onClick={() => setType(t.value)}>{t.label}</Pill>
          ))}
        </div>
      </div>

      {favourites.length > 0 && type === "all" && (
        <Block title="Favourites">
          <div className="grid grid-cols-3 sm:grid-cols-6 gap-3">
            {favourites.map((s) => <ShowTile key={s.id} show={s} onOpen={() => setSheet({ show: s })} />)}
          </div>
        </Block>
      )}

      <Block title={`${filtered.length} ${filtered.length === 1 ? "title" : "titles"}`}>
        {isLoading ? (
          <Skeleton h={256} />
        ) : filtered.length === 0 ? (
          <Empty>Nothing here yet — add what you watch from the + on Today.</Empty>
        ) : (
          <div className="grid grid-cols-3 sm:grid-cols-4 gap-x-3 gap-y-4">
            {filtered.map((s) => <ShowTile key={s.id} show={s} onOpen={() => setSheet({ show: s })} />)}
          </div>
        )}
      </Block>

      {sheet && <ShowSheet initial={sheet.show} defaultDate={localISODate()} onClose={() => setSheet(null)} />}
    </main>
  );
}
