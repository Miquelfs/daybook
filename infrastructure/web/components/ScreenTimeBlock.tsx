"use client";

import { useState } from "react";
import Link from "next/link";
import { Check, AlertCircle, ImagePlus } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { fmtMin, screenApi, type ScreenSplit, type ScreenTimeDay } from "@/lib/screen-time-api";
import { ScreenshotImport } from "@/components/screen/ScreenshotImport";
import { CLASS_COLOR, ClassDot } from "@/components/screen/ClassPicker";

function ScreenTimeEntry({
  date,
  initialHours = "",
  initialMins = "",
  onSaved,
}: {
  date: string;
  initialHours?: string;
  initialMins?: string;
  onSaved: () => void;
}) {
  const qc = useQueryClient();
  const [hours, setHours] = useState(initialHours);
  const [mins, setMins] = useState(initialMins);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    const total = (parseFloat(hours) || 0) * 60 + (parseFloat(mins) || 0);
    if (total <= 0) return;
    setSaving(true);
    setError(null);
    try {
      // Manual: only the total changes — a screenshot's apps for the day stay.
      await screenApi.save({ date, total_minutes: total, source: "manual" });
      qc.invalidateQueries({ queryKey: ["screen-time"] });
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Network error");
    } finally {
      setSaving(false);
    }
  };

  const numCls = `w-12 bg-[#18181B] border border-[#27272A] rounded-md px-1 py-2 text-base text-[#FAFAFA]
                  placeholder:text-[#3F3F46] focus:outline-none focus:border-[#F59E0B] transition-colors tabular-nums text-center`;
  return (
    <div className="flex items-center gap-1.5">
      <input type="number" min="0" max="23" placeholder="0" value={hours}
             onChange={(e) => setHours(e.target.value)} onKeyDown={(e) => e.key === "Enter" && save()} className={numCls} />
      <span className="text-xs text-[#52525B]">h</span>
      <input type="number" min="0" max="59" placeholder="0" value={mins}
             onChange={(e) => setMins(e.target.value)} onKeyDown={(e) => e.key === "Enter" && save()} className={numCls} />
      <span className="text-xs text-[#52525B]">m</span>
      <button type="button" onClick={save} disabled={saving} aria-label="Save"
              className="ml-auto flex items-center justify-center w-7 h-7 rounded-md bg-[#F59E0B]/10 border border-[#F59E0B]/40
                         text-[#F59E0B] hover:bg-[#F59E0B]/20 transition-colors disabled:opacity-40 shrink-0">
        <Check size={13} />
      </button>
      {error && (
        <span className="text-red-400" title={error}><AlertCircle size={11} /></span>
      )}
    </div>
  );
}

/** Productive / neutral / distracting / unsorted as one thin bar. */
export function SplitBar({ split, className = "h-1.5" }: { split: ScreenSplit; className?: string }) {
  const total = split.productive + split.neutral + split.distracting + split.unsorted || 1;
  return (
    <div className={`flex rounded-full overflow-hidden bg-[#18181B] ${className}`}>
      {(["productive", "neutral", "distracting", "unsorted"] as const).map((k) =>
        split[k] > 0 ? <div key={k} style={{ width: `${(split[k] / total) * 100}%`, background: CLASS_COLOR[k] }} /> : null)}
    </div>
  );
}

export function ScreenTimeBlock({ date }: { date: string }) {
  const [editing, setEditing] = useState(false);
  const [importing, setImporting] = useState(false);

  const { data, isLoading } = useQuery<ScreenTimeDay>({
    queryKey: ["screen-time", date],
    queryFn: () => screenApi.day(date),
    staleTime: 30 * 60_000,
    gcTime: 60 * 60_000,
    refetchOnWindowFocus: false,
  });

  if (isLoading) {
    return <div className="h-16 rounded-xl bg-[#0D0D0F] border border-[#27272A] animate-pulse" />;
  }

  const totalMinutes = data?.total_minutes ?? null;
  const sheet = importing && <ScreenshotImport onClose={() => setImporting(false)} />;

  if (!totalMinutes || editing) {
    return (
      <div className="border border-dashed border-[#27272A] rounded-xl p-3 flex flex-col gap-2.5">
        <button type="button" onClick={() => setImporting(true)}
                className="flex items-center justify-center gap-1.5 rounded-lg bg-[#F59E0B]/10 border border-[#F59E0B]/30
                           text-[#F59E0B] text-xs py-2 hover:bg-[#F59E0B]/20 transition-colors">
          <ImagePlus size={13} />Screenshot
        </button>
        <p className="text-[10px] text-[#52525B] uppercase tracking-wide">or type the total</p>
        <ScreenTimeEntry
          date={date}
          initialHours={totalMinutes ? String(Math.floor(totalMinutes / 60)) : ""}
          initialMins={totalMinutes ? String(Math.round(totalMinutes % 60)) : ""}
          onSaved={() => setEditing(false)}
        />
        {sheet}
      </div>
    );
  }

  const topApps = data?.app_usage.slice(0, 3) ?? [];
  const split = data?.split;

  return (
    <div className="bg-[#0D0D0F] border border-[#27272A] rounded-2xl px-3 py-3 space-y-2.5">
      <div className="flex items-start justify-between gap-1">
        <button type="button" onClick={() => setEditing(true)} title="Edit the total" className="flex flex-col gap-0.5 text-left">
          <span className="text-xl font-semibold text-[#FAFAFA] tabular-nums leading-none">{fmtMin(totalMinutes)}</span>
          {data?.unlocks != null && (
            <span className="text-[10px] text-[#52525B] tabular-nums">{data.unlocks} pickups</span>
          )}
        </button>
        <button type="button" onClick={() => setImporting(true)} aria-label="Add a screenshot"
                className="text-[#52525B] hover:text-[#F59E0B] transition-colors">
          <ImagePlus size={14} />
        </button>
      </div>

      {split && (
        <Link href="/health/screen" className="block space-y-1" title="Health → Screen">
          <SplitBar split={split} />
          <p className="text-[10px] text-[#52525B] tabular-nums truncate">
            {fmtMin(split.productive)} prod · {fmtMin(split.distracting)} distr
          </p>
        </Link>
      )}

      {topApps.length > 0 && (
        <div className="space-y-1">
          {topApps.map((app) => (
            <div key={app.bundle_id} className="flex items-center gap-1.5">
              <ClassDot cls={app.cls} />
              <span className="text-[10px] text-[#71717A] truncate flex-1">
                {app.app_name ?? app.bundle_id.split(".").pop()}
              </span>
              <span className="text-[10px] text-[#52525B] tabular-nums shrink-0">{fmtMin(app.minutes)}</span>
            </div>
          ))}
        </div>
      )}
      {sheet}
    </div>
  );
}
