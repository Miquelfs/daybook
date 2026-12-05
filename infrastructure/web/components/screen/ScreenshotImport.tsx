"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle, ImagePlus, X } from "lucide-react";
import { Sheet, inputCls } from "@/components/plan/Sheet";
import {
  fmtMin, screenApi, type DraftApp, type ScreenClass, type ScreenDraft,
} from "@/lib/screen-time-api";
import { ClassPicker } from "@/components/screen/ClassPicker";

/** Screen Time screenshots → Claude reads them → a draft you check → saved for the day they show.
 *  Adding a screenshot later re-reads all of them together (one call, its cost shown). */
export function ScreenshotImport({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<ScreenDraft | null>(null);
  const [apps, setApps] = useState<DraftApp[]>([]);
  const [hours, setHours] = useState("");
  const [mins, setMins] = useState("");
  const [date, setDate] = useState("");
  const [pickups, setPickups] = useState("");
  const [picked, setPicked] = useState<Record<string, ScreenClass>>({});
  const [saved, setSaved] = useState<string | null>(null);

  const load = (d: ScreenDraft) => {
    setDraft(d);
    setApps(d.apps);
    setDate(d.date);
    setHours(d.total_minutes != null ? String(Math.floor(d.total_minutes / 60)) : "");
    setMins(d.total_minutes != null ? String(Math.round(d.total_minutes % 60)) : "");
    setPickups(d.pickups != null ? String(d.pickups) : "");
  };

  /** Read new screenshots together with the ones already picked. */
  const read = async (fs: File[]) => {
    if (input.current) input.current.value = "";     // so picking the same file again still fires
    if (!fs.length) return;
    const all = [...files, ...fs].slice(0, 4);
    setError(null);
    setBusy(all.length > 1 ? `Claude is reading ${all.length} screenshots…` : "Claude is reading the screenshot…");
    try {
      load(await screenApi.readWithClaude(all));
      setFiles(all);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Claude couldn't read them");
    } finally {
      setBusy(null);
    }
  };

  const total = (parseFloat(hours) || 0) * 60 + (parseFloat(mins) || 0);
  const listed = apps.reduce((s, a) => s + a.minutes, 0);

  const save = async () => {
    if (!draft || total <= 0 || !date) return;
    setBusy("Saving…");
    setError(null);
    try {
      for (const [key, cls] of Object.entries(picked)) await screenApi.setClass(key, cls);
      await screenApi.save({
        date, total_minutes: total, unlocks: pickups ? parseInt(pickups) : null,
        notifications: draft.notifications, source: "screenshot", categories: draft.categories,
        app_usage: apps.map((a) => ({ name: a.name, minutes: a.minutes })),
      });
      qc.invalidateQueries({ queryKey: ["screen-time"] });
      setSaved(date);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save");
    } finally {
      setBusy(null);
    }
  };

  const setApp = (i: number, patch: Partial<DraftApp>) =>
    setApps((xs) => xs.map((a, j) => (j === i ? { ...a, ...patch } : a)));

  return (
    <Sheet title="Screen Time screenshot" onClose={onClose}>
      <input ref={input} type="file" accept="image/*" multiple className="hidden"
             onChange={(e) => read(Array.from(e.target.files ?? []))} />

      {saved ? (
        <div className="space-y-3">
          <p className="text-sm text-[#A1A1AA]">
            Saved for <Link href={`/day/${saved}`} className="text-[#FAFAFA] underline underline-offset-2">{saved}</Link>.
          </p>
          <div className="flex gap-3 text-xs">
            <Link href="/health/screen" className="text-[#F59E0B]">Health → Screen</Link>
            <button onClick={onClose} className="text-[#71717A] ml-auto">Done</button>
          </div>
        </div>
      ) : !draft ? (
        <div className="space-y-3">
          <p className="text-xs text-[#71717A]">
            Settings → Screen Time → See All Activity → <span className="text-[#A1A1AA]">Day</span>, on yesterday.
            Take one screenshot of the top (total + categories) and one or two of the Most Used list,
            and pick them together. Claude reads them; you check the numbers before saving.
          </p>
          <button type="button" disabled={!!busy} onClick={() => input.current?.click()}
                  className="w-full flex items-center justify-center gap-2 rounded-xl border border-dashed border-[#F59E0B]/50 bg-[#F59E0B]/5 text-[#F59E0B] text-sm py-6 disabled:opacity-60">
            <ImagePlus size={16} />{busy ?? "Choose screenshots"}
          </button>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex items-start gap-2">
            <p className="flex-1 text-[11px] text-[#71717A] tabular-nums">
              {files.length} screenshot{files.length === 1 ? "" : "s"} read by Claude
              {draft.cost_usd != null && <> · ${draft.cost_usd < 0.01 ? draft.cost_usd.toFixed(4) : draft.cost_usd.toFixed(3)}</>}
            </p>
            <button type="button" disabled={!!busy} onClick={() => input.current?.click()}
                    className="shrink-0 inline-flex items-center gap-1 text-xs text-[#F59E0B] disabled:opacity-50">
              <ImagePlus size={13} />{files.length >= 4 ? "Max 4" : "Add screenshot"}
            </button>
          </div>

          {draft.warnings.length > 0 && (
            <ul className="space-y-1">
              {draft.warnings.map((w) => (
                <li key={w} className="flex gap-1.5 text-xs text-rose-400"><AlertCircle size={12} className="shrink-0 mt-0.5" />{w}</li>
              ))}
            </ul>
          )}

          <div className="grid grid-cols-3 gap-2">
            <label className="col-span-3 sm:col-span-1 min-w-0">
              <span className="text-[10px] text-[#52525B] uppercase tracking-widest">Day</span>
              <input type="date" value={date} onChange={(e) => setDate(e.target.value)}
                     className={`${inputCls} min-w-0 max-w-full appearance-none`} />
            </label>
            <label>
              <span className="text-[10px] text-[#52525B] uppercase tracking-widest">Total</span>
              <div className="flex items-center gap-1">
                <input inputMode="numeric" value={hours} onChange={(e) => setHours(e.target.value)} className={`${inputCls} px-2 text-center`} />
                <span className="text-xs text-[#52525B]">h</span>
                <input inputMode="numeric" value={mins} onChange={(e) => setMins(e.target.value)} className={`${inputCls} px-2 text-center`} />
                <span className="text-xs text-[#52525B]">m</span>
              </div>
            </label>
            <label>
              <span className="text-[10px] text-[#52525B] uppercase tracking-widest">Pickups</span>
              <input inputMode="numeric" value={pickups} onChange={(e) => setPickups(e.target.value)} className={inputCls} />
            </label>
          </div>
          {draft.existing?.total_minutes != null && (
            <p className="text-xs text-[#71717A]">Replaces the saved {fmtMin(draft.existing.total_minutes)} for that day.</p>
          )}

          {draft.categories.length > 0 && (
            <p className="text-xs text-[#71717A]">
              {draft.categories.map((c) => `${c.name} ${fmtMin(c.minutes)}`).join(" · ")}
            </p>
          )}

          <div>
            <div className="flex items-baseline justify-between mb-1.5">
              <p className="text-[10px] text-[#52525B] uppercase tracking-widest">Apps &amp; sites</p>
              <p className="text-[10px] text-[#52525B] tabular-nums">
                {fmtMin(listed)} listed
              </p>
            </div>
            <ul className="divide-y divide-[#18181B] bg-[#18181B]/40 rounded-xl">
              {apps.map((a, i) => {
                const cls = picked[a.key] ?? a.cls;
                return (
                  <li key={a.id} className="px-3 py-2 space-y-1.5">
                    <div className="flex items-center gap-2">
                      <input value={a.name} onChange={(e) => setApp(i, { name: e.target.value })}
                             className="flex-1 min-w-0 bg-transparent text-sm text-[#FAFAFA] outline-none" />
                      <input inputMode="numeric" value={Math.round(a.minutes)}
                             onChange={(e) => setApp(i, { minutes: parseFloat(e.target.value) || 0 })}
                             className="w-12 bg-[#18181B] border border-[#27272A] rounded px-1 py-0.5 text-xs text-right tabular-nums outline-none focus:border-[#F59E0B]" />
                      <span className="text-xs text-[#52525B]">m</span>
                      <button onClick={() => setApps((xs) => xs.filter((_, j) => j !== i))} aria-label={`Drop ${a.name}`}>
                        <X size={13} className="text-[#52525B]" />
                      </button>
                    </div>
                    <ClassPicker value={cls} onChange={(c) => c && setPicked((p) => ({ ...p, [a.key]: c }))} />
                  </li>
                );
              })}
              {apps.length === 0 && <li className="px-3 py-2 text-xs text-[#52525B]">No apps read.</li>}
            </ul>
            {apps.some((a) => !(picked[a.key] ?? a.cls)) && (
              <p className="text-[10px] text-[#52525B] mt-1.5">
                Unplaced apps count as unsorted until you pick — once per app, remembered.
              </p>
            )}
          </div>

          <div className="flex items-center gap-3">
            <p className="text-[10px] text-[#52525B]">
              {total > listed + 0.5 ? `${fmtMin(total - listed)} not listed (deleted apps) counts as distracting.` : ""}
            </p>
            <button type="button" onClick={save} disabled={!!busy || total <= 0}
                    className="ml-auto text-xs bg-[#F59E0B]/10 border border-[#F59E0B]/30 text-[#F59E0B] hover:bg-[#F59E0B]/20 rounded-lg px-3 py-1.5 disabled:opacity-40">
              {busy ?? "Save"}
            </button>
          </div>
        </div>
      )}

      {error && (
        <p className="flex gap-1.5 text-xs text-rose-400"><AlertCircle size={12} className="shrink-0 mt-0.5" />{error}</p>
      )}
    </Sheet>
  );
}
