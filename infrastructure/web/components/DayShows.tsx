"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { Show } from "@/lib/shows-api";
import { watchedSpan, SHOW_TYPE_LABEL } from "@/lib/shows-api";
import { SectionLabel } from "@/components/MorningBrief";
import { Poster, Stars } from "@/components/shows/ShowForm";
import { ShowSheet } from "@/components/shows/ShowSheet";

/** What you watched on this day — a title watched over several days shows on each of them. */
export function DayShows({ date }: { date: string }) {
  const [editing, setEditing] = useState<Show | null>(null);

  const { data: shows = [] } = useQuery<Show[]>({
    queryKey: ["day-shows", date],
    queryFn: async () => {
      const res = await fetch(`/api/shows?date=${date}`);
      if (!res.ok) throw new Error(`${res.status}`);
      return res.json();
    },
    staleTime: 0,
    retry: 2,
  });

  if (shows.length === 0) return null;

  return (
    <>
      <section>
        <SectionLabel>Watched</SectionLabel>
        <div className="flex flex-col gap-2 mt-2">
          {shows.map((s) => {
            const span = s.date_started && s.date_started !== s.date_watched ? watchedSpan(s, false) : null;
            return (
              <button key={s.id} onClick={() => setEditing(s)}
                className="text-left bg-[#0D0D0F] border border-[#27272A] rounded-2xl px-3 py-2.5 flex items-center gap-3 hover:border-[#3F3F46] transition-colors">
                <Poster show={s} className="w-9" />
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium text-[#FAFAFA] truncate">{s.title}</p>
                  <p className="text-xs text-[#52525B] truncate">
                    {[SHOW_TYPE_LABEL[s.type ?? ""], s.platform, s.companions && `with ${s.companions}`, span].filter(Boolean).join(" · ")}
                  </p>
                </div>
                {s.rating_mf != null && <Stars value={s.rating_mf} size={11} />}
              </button>
            );
          })}
        </div>
      </section>
      {editing && <ShowSheet initial={editing} onClose={() => setEditing(null)} />}
    </>
  );
}
