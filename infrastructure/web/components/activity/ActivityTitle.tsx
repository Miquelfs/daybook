"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Check, Pencil, Undo2, X } from "lucide-react";

/**
 * The activity's name, renamable in place. Your name survives Garmin resyncs
 * (domains/health/activity_names.py); clearing it — or "Garmin's name" — goes back to the original.
 */
export function ActivityTitle({ id, title, name, renamedFrom }: {
  id: string;
  /** What the page shows (a gym session may show its plan session instead of a generic name). */
  title: string;
  /** The stored name, edited here. */
  name: string | null;
  renamedFrom?: string | null;
}) {
  const router = useRouter();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(name ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(next: string) {
    setSaving(true);
    setError(null);
    try {
      const res = await fetch(`/api/activities/${encodeURIComponent(id)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: next }),
      });
      if (!res.ok) throw new Error(`Couldn't rename (${res.status})`);
      setEditing(false);
      router.refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't rename");
    } finally {
      setSaving(false);
    }
  }

  if (editing) {
    return (
      <div>
        <div className="flex items-center gap-1.5">
          <input autoFocus value={value} onChange={(e) => setValue(e.target.value)} disabled={saving}
            onKeyDown={(e) => { if (e.key === "Enter") save(value); if (e.key === "Escape") setEditing(false); }}
            placeholder={renamedFrom ?? name ?? "Name"}
            className="flex-1 min-w-0 bg-[#18181B] border border-[#3F3F46] rounded-lg px-2.5 py-1 text-xl font-semibold tracking-tight text-[#FAFAFA] outline-none focus:border-[#F59E0B]" />
          <button type="button" onClick={() => save(value)} disabled={saving || !value.trim()} aria-label="Save name"
            className="p-1.5 rounded-lg text-[#F59E0B] hover:bg-[#27272A] disabled:opacity-40"><Check size={18} /></button>
          <button type="button" onClick={() => { setEditing(false); setValue(name ?? ""); }} aria-label="Cancel"
            className="p-1.5 rounded-lg text-[#71717A] hover:bg-[#27272A]"><X size={18} /></button>
        </div>
        {renamedFrom != null && (
          <button type="button" onClick={() => save("")} disabled={saving}
            className="mt-1 inline-flex items-center gap-1 text-[11px] text-[#71717A] hover:text-[#A1A1AA]">
            <Undo2 size={11} />Back to Garmin&apos;s name{renamedFrom ? ` (“${renamedFrom}”)` : ""}
          </button>
        )}
        {error && <p className="text-[11px] text-rose-400 mt-1">{error}</p>}
      </div>
    );
  }

  return (
    <div className="flex items-center gap-1.5 min-w-0 group">
      <h1 className="text-2xl font-semibold tracking-tight truncate">{title}</h1>
      <button type="button" onClick={() => { setValue(name ?? title); setEditing(true); }} aria-label="Rename"
        title={renamedFrom ? `Renamed — Garmin called it “${renamedFrom}”` : "Rename"}
        className="shrink-0 p-1 rounded-md text-[#52525B] hover:text-[#A1A1AA] hover:bg-[#18181B]">
        <Pencil size={14} />
      </button>
    </div>
  );
}
