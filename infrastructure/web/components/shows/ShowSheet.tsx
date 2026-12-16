"use client";

import { useEffect } from "react";
import { X } from "lucide-react";
import type { Show } from "@/lib/shows-api";
import { ShowForm } from "@/components/shows/ShowForm";

/** The show form in a bottom sheet — add (with a day) or edit one title. */
export function ShowSheet({ initial, defaultDate, onClose }: { initial?: Show; defaultDate?: string; onClose: () => void }) {
  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = prev; };
  }, []);
  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60" onClick={onClose}>
      <div className="w-full sm:max-w-md bg-[#111113] border border-[#27272A] rounded-t-2xl sm:rounded-2xl p-5 pb-8 max-h-[90dvh] overflow-y-auto overscroll-contain"
           onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between mb-4">
          <p className="text-sm font-semibold">{initial ? "Edit" : "Add a film or series"}</p>
          <button onClick={onClose} className="p-1.5 rounded-lg hover:bg-[#27272A]" aria-label="Close"><X size={16} className="text-[#71717A]" /></button>
        </div>
        <ShowForm key={initial?.id ?? "new"} initial={initial} defaultDate={defaultDate} onSaved={onClose} onDeleted={onClose} />
      </div>
    </div>
  );
}
