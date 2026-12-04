"use client";

import type { ScreenClass } from "@/lib/screen-time-api";

/** Each class's colour — only for small markers and chart bars (DESIGN.md). */
export const CLASS_COLOR: Record<ScreenClass | "unsorted", string> = {
  productive: "var(--viz-calm)",
  neutral: "var(--viz-axis)",
  distracting: "var(--viz-hot)",
  unsorted: "var(--viz-grid)",
};

const OPTIONS: { value: ScreenClass; label: string }[] = [
  { value: "productive", label: "Productive" },
  { value: "neutral", label: "Neutral" },
  { value: "distracting", label: "Distracting" },
];

export function ClassDot({ cls }: { cls: ScreenClass | null }) {
  return <span className="inline-block w-1.5 h-1.5 rounded-full shrink-0"
               style={{ background: CLASS_COLOR[cls ?? "unsorted"] }} />;
}

/** Three small choices; the picked one in amber (the app's one accent). */
export function ClassPicker({ value, onChange, clearable = false }: {
  value: ScreenClass | null;
  onChange: (c: ScreenClass | null) => void;
  clearable?: boolean;
}) {
  return (
    <div className="flex gap-1">
      {OPTIONS.map((o) => (
        <button key={o.value} type="button"
                onClick={() => onChange(clearable && value === o.value ? null : o.value)}
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] transition-colors ${
                  value === o.value ? "border-[#F59E0B] text-[#F59E0B] bg-[#F59E0B]/10"
                                    : "border-[#27272A] text-[#52525B] hover:text-[#A1A1AA]"}`}>
          <ClassDot cls={o.value} />{o.label}
        </button>
      ))}
    </div>
  );
}
