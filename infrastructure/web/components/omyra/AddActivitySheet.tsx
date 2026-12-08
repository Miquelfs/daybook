"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { activityIcon } from "@/lib/api";
import { localISODate } from "@/lib/dates";

const SPORT_TYPES = [
  "running", "cycling", "swimming", "hiking", "walking",
  "strength_training", "yoga", "tennis", "rowing", "other",
];

type ImportResult = { activity_id: string; status: "created" | "merged" | "exists"; date: string };

const IMPORT_SAID: Record<ImportResult["status"], string> = {
  created: "Added",
  merged: "Merged into the watch's recording",
  exists: "Already in Daybook",
};

/** A ride done in MyWhoosh / Zwift without the watch: its .fit, or Intervals.icu (MyWhoosh uploads there). */
function TrainerImport({ onSaved }: { onSaved: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<"file" | "pull" | null>(null);
  const [done, setDone] = useState<ImportResult[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run(kind: "file" | "pull", req: () => Promise<Response>) {
    setBusy(kind); setError(null); setDone(null);
    try {
      const res = await req();
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setError(data.detail ?? `Failed (${res.status})`); return; }
      const out: ImportResult[] = kind === "file" ? [data] : data.imported ?? [];
      setDone(out);
      if (out.length) onSaved();
    } catch { setError("Couldn't reach the Pi"); }
    finally { setBusy(null); }
  }

  function upload(file: File) {
    const fd = new FormData();
    fd.append("file", file);
    run("file", () => fetch("/api/activities/import-fit", { method: "POST", body: fd }));
  }

  return (
    <div className="flex flex-col gap-2 pb-4 mb-4 border-b border-[#27272A]">
      <p className="text-[10px] uppercase tracking-wider text-[#71717A]">From a trainer app</p>
      <p className="text-xs text-[#71717A]">A MyWhoosh / Zwift ride without the watch: power, HR, cadence — linked to the day&apos;s planned session and counted in your load. If the watch recorded it too, the file merges into that.</p>
      <div className="flex gap-2">
        <button type="button" disabled={!!busy} onClick={() => input.current?.click()}
          className="flex-1 text-xs px-3 py-2 rounded-lg border border-[#27272A] text-[#A1A1AA] hover:text-[#FAFAFA] disabled:text-[#52525B]">
          {busy === "file" ? "Importing…" : "Upload .fit"}
        </button>
        <button type="button" disabled={!!busy} onClick={() => run("pull", () => fetch("/api/activities/import-intervals", { method: "POST" }))}
          className="flex-1 text-xs px-3 py-2 rounded-lg border border-[#27272A] text-[#A1A1AA] hover:text-[#FAFAFA] disabled:text-[#52525B]">
          {busy === "pull" ? "Pulling…" : "Pull from Intervals.icu"}
        </button>
        <input ref={input} type="file" accept=".fit,.FIT,.gz,application/octet-stream" className="hidden"
          onChange={e => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
      </div>
      {error && <p className="text-xs text-[#EF4444]">{error}</p>}
      {done && done.length === 0 && <p className="text-xs text-[#71717A]">No new trainer rides on Intervals.icu (last 14 days).</p>}
      {done?.map(r => (
        <Link key={r.activity_id} href={`/activity/${encodeURIComponent(r.activity_id)}`}
          className="text-xs text-[#A1A1AA] hover:text-[#F59E0B]">
          {IMPORT_SAID[r.status]} · {r.date} → open the ride
        </Link>
      ))}
      <p className="text-[10px] text-[#52525B]">Hourly, rides on Intervals.icu come in by themselves.</p>
    </div>
  );
}

type ActivityForm = {
  date: string;
  activity_type: string;
  name: string;
  duration_minutes: string;
  distance_km: string;
  elevation_m: string;
  avg_heart_rate: string;
  user_notes: string;
  user_rating: number | null;
};

export function AddActivitySheet({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState<ActivityForm>({
    date: localISODate(),
    activity_type: "running",
    name: "",
    duration_minutes: "",
    distance_km: "",
    elevation_m: "",
    avg_heart_rate: "",
    user_notes: "",
    user_rating: null,
  });
  const [saving, setSaving] = useState(false);
  const set = (key: keyof ActivityForm, value: string | number | null) =>
    setForm(f => ({ ...f, [key]: value }));

  async function save() {
    if (!form.activity_type) return;
    setSaving(true);
    try {
      const body: Record<string, unknown> = {
        date: form.date,
        activity_type: form.activity_type,
        name: form.name || form.activity_type,
        duration_seconds: form.duration_minutes ? parseFloat(form.duration_minutes) * 60 : null,
        distance_meters: form.distance_km ? parseFloat(form.distance_km) * 1000 : null,
        elevation_gain_meters: form.elevation_m ? parseFloat(form.elevation_m) : null,
        avg_heart_rate: form.avg_heart_rate ? parseFloat(form.avg_heart_rate) : null,
        user_notes: form.user_notes || null,
        user_rating: form.user_rating,
      };
      const res = await fetch("/api/activities", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (res.ok) { onSaved(); onClose(); }
    } finally { setSaving(false); }
  }

  const RATING_COLORS: Record<number, string> = {
    1: "#EF4444", 2: "#EF4444", 3: "#F97316", 4: "#F59E0B", 5: "#EAB308",
    6: "#84CC16", 7: "#22C55E", 8: "#22C55E", 9: "#10B981", 10: "#10B981",
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60" onClick={onClose}>
      <div className="w-full sm:max-w-md bg-[#09090B] border border-[#27272A] rounded-t-2xl sm:rounded-xl p-5 pb-8 sm:pb-5 max-h-[90dvh] overflow-y-auto" onClick={e => e.stopPropagation()}>
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-sm font-semibold">Add activity</h2>
          <button onClick={onClose} className="text-[#52525B] hover:text-[#A1A1AA] text-lg leading-none">×</button>
        </div>
        <TrainerImport onSaved={onSaved} />
        <p className="text-[10px] uppercase tracking-wider text-[#71717A] mb-2">By hand</p>
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap gap-1.5">
            {SPORT_TYPES.map(s => (
              <button key={s} type="button" onClick={() => set("activity_type", s)}
                className={`text-xs px-2.5 py-1.5 rounded-lg border transition-colors capitalize ${form.activity_type === s ? "bg-[#F59E0B]/20 border-[#F59E0B]/60 text-[#F59E0B]" : "border-[#27272A] text-[#52525B] hover:text-[#A1A1AA]"}`}>
                {activityIcon(s)} {s.replace(/_/g, " ")}
              </button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div><label className="text-xs text-[#71717A] mb-1 block">Date</label>
              <input type="date" className="w-full bg-[#18181B] border border-[#27272A] rounded-lg px-3 py-2 text-sm text-[#FAFAFA] outline-none focus:border-[#F59E0B]" value={form.date} onChange={e => set("date", e.target.value)} /></div>
            <div><label className="text-xs text-[#71717A] mb-1 block">Name (optional)</label>
              <input className="w-full bg-[#18181B] border border-[#27272A] rounded-lg px-3 py-2 text-sm text-[#FAFAFA] outline-none focus:border-[#F59E0B]" placeholder="e.g. Morning run" value={form.name} onChange={e => set("name", e.target.value)} /></div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div><label className="text-xs text-[#71717A] mb-1 block">Duration (min)</label>
              <input type="number" min={0} className="w-full bg-[#18181B] border border-[#27272A] rounded-lg px-3 py-2 text-sm text-[#FAFAFA] outline-none focus:border-[#F59E0B]" placeholder="60" value={form.duration_minutes} onChange={e => set("duration_minutes", e.target.value)} /></div>
            <div><label className="text-xs text-[#71717A] mb-1 block">Distance (km)</label>
              <input type="number" min={0} step="0.1" className="w-full bg-[#18181B] border border-[#27272A] rounded-lg px-3 py-2 text-sm text-[#FAFAFA] outline-none focus:border-[#F59E0B]" placeholder="5.0" value={form.distance_km} onChange={e => set("distance_km", e.target.value)} /></div>
            <div><label className="text-xs text-[#71717A] mb-1 block">Elevation (m)</label>
              <input type="number" min={0} className="w-full bg-[#18181B] border border-[#27272A] rounded-lg px-3 py-2 text-sm text-[#FAFAFA] outline-none focus:border-[#F59E0B]" placeholder="100" value={form.elevation_m} onChange={e => set("elevation_m", e.target.value)} /></div>
            <div><label className="text-xs text-[#71717A] mb-1 block">Avg HR (bpm)</label>
              <input type="number" min={0} className="w-full bg-[#18181B] border border-[#27272A] rounded-lg px-3 py-2 text-sm text-[#FAFAFA] outline-none focus:border-[#F59E0B]" placeholder="145" value={form.avg_heart_rate} onChange={e => set("avg_heart_rate", e.target.value)} /></div>
          </div>
          <div>
            <label className="text-xs text-[#71717A] mb-2 block">How did it feel?</label>
            <div className="flex gap-1.5 flex-wrap">
              {[1,2,3,4,5,6,7,8,9,10].map(n => (
                <button key={n} type="button" onClick={() => set("user_rating", form.user_rating === n ? null : n)}
                  className="w-8 h-8 rounded-lg text-xs font-semibold transition-all"
                  style={form.user_rating === n ? { backgroundColor: RATING_COLORS[n], color: "#09090B" } : { backgroundColor: "#18181B", color: "#52525B" }}>{n}</button>
              ))}
            </div>
          </div>
          <div><label className="text-xs text-[#71717A] mb-1 block">Notes</label>
            <textarea rows={2} className="w-full bg-[#18181B] border border-[#27272A] rounded-lg px-3 py-2 text-sm text-[#FAFAFA] outline-none focus:border-[#F59E0B] resize-none placeholder:text-[#3F3F46]"
              placeholder="How did it go?" value={form.user_notes} onChange={e => set("user_notes", e.target.value)} /></div>
          <button disabled={saving} onClick={save}
            className="w-full bg-[#F59E0B] hover:bg-[#D97706] disabled:bg-[#27272A] disabled:text-[#52525B] text-[#09090B] font-semibold rounded-lg py-2.5 text-sm transition-colors mt-1">
            {saving ? "Saving…" : "Log activity"}
          </button>
        </div>
      </div>
    </div>
  );
}
