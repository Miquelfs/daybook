"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, CalendarPlus, Pencil, Trash2 } from "lucide-react";
import { LifeGrid, LifeLegend, colorHex } from "@/components/LifeGrid";
import { AddPeriodSheet } from "@/components/life/AddPeriodSheet";
import { AddEventSheet } from "@/components/life/AddEventSheet";
import { YearPanel } from "@/components/life/YearPanel";
import { api, type LifeGridResponse, type LifePeriod, type LifeEvent, type LifeWeekCell } from "@/lib/api";

const EVENT_TYPE_COLORS: Record<string, string> = {
  career:       "#60a5fa", // blue
  relationship: "#f472b6", // pink
  travel:       "#34d399", // emerald
  loss:         "#a1a1aa", // zinc
  achievement:  "#fbbf24", // amber
  other:        "#a78bfa", // violet
};

interface Props {
  grid: LifeGridResponse;
  periods: LifePeriod[];
  events: LifeEvent[];
}

export function LifeGridClient({ grid, periods, events }: Props) {
  const qc = useQueryClient();

  const [periodSheetOpen, setPeriodSheetOpen] = useState(false);
  const [eventSheetOpen, setEventSheetOpen]   = useState(false);
  const [editingPeriod, setEditingPeriod]     = useState<LifePeriod | null>(null);
  const [editingEvent, setEditingEvent]       = useState<LifeEvent | null>(null);
  const [fabOpen, setFabOpen]                 = useState(false);
  const [showArchive, setShowArchive]         = useState(false);
  const [mergeByLabel, setMergeByLabel]       = useState(false);

  // Highlight: the periods of one name (all its stints) or one period — every other week dims
  const [focus, setFocus] = useState<{ label: string; ids: number[] } | null>(null);
  const [week, setWeek]   = useState<LifeWeekCell | null>(null);
  const [year, setYear]   = useState<number | null>(null);
  const focusIds = useMemo(() => (focus ? new Set(focus.ids) : null), [focus]);

  function focusLabel(label: string, ids: number[]) {
    setFocus((f) => (f && f.label === label && f.ids.join() === ids.join() ? null : { label, ids }));
  }
  function focusAndShow(label: string, ids: number[]) {
    focusLabel(label, ids);
    if (typeof window !== "undefined") window.scrollTo({ top: 0, behavior: "smooth" });
  }

  // Category filter: empty set = all visible
  const [visibleCategories, setVisibleCategories] = useState<Set<string>>(new Set());
  const [eventsOnly, setEventsOnly]               = useState(false);

  const { mutate: deletePeriod } = useMutation({
    mutationFn: (id: number) => api.deletePeriod(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["life-grid"] });
      qc.invalidateQueries({ queryKey: ["life-periods"] });
    },
  });

  const { mutate: deleteEvent } = useMutation({
    mutationFn: (id: number) => api.deleteEvent(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["life-grid"] });
      qc.invalidateQueries({ queryKey: ["life-events"] });
    },
  });

  function toggleCategory(cat: string) {
    setVisibleCategories((prev) => {
      if (prev.size === 0) return new Set([cat]);
      const next = new Set(prev);
      if (next.has(cat)) {
        next.delete(cat);
        if (next.size === 0) return new Set();
      } else {
        next.add(cat);
      }
      return next;
    });
  }

  const currentAge = (() => {
    const bd = new Date(grid.birthdate);
    const today = new Date(grid.today);
    return (
      today.getFullYear() -
      bd.getFullYear() -
      (today < new Date(today.getFullYear(), bd.getMonth(), bd.getDate()) ? 1 : 0)
    );
  })();

  const weeksLived     = grid.cells.filter((c) => c.is_past || c.is_current).length;
  const weeksRemaining = grid.cells.length - weeksLived;

  const todayStr  = grid.today;
  const lifeEndStr = (() => {
    const bd = new Date(grid.birthdate);
    bd.setFullYear(bd.getFullYear() + 100);
    return bd.toISOString().slice(0, 10);
  })();
  const totalLifeDays = (new Date(lifeEndStr).getTime() - new Date(grid.birthdate).getTime()) / 86400000;
  const livedDays     = (new Date(todayStr).getTime() - new Date(grid.birthdate).getTime()) / 86400000;

  function periodStats(p: LifePeriod) {
    const start    = new Date(p.start_date).getTime();
    const rawEnd   = p.end_date ? new Date(p.end_date).getTime() : new Date(todayStr).getTime();
    const lifeEnd  = new Date(lifeEndStr).getTime();
    const birth    = new Date(grid.birthdate).getTime();
    const durDays  = (rawEnd - start) / 86400000;
    const pctLife  = Math.round((durDays / totalLifeDays) * 100 * 10) / 10;
    const pctLived = Math.round((durDays / livedDays) * 100 * 10) / 10;
    const ongoing  = !p.end_date;
    return { pctLife, pctLived, ongoing };
  }

  // Group periods by category, sorted by start_date within each group
  const periodsByCategory = periods.reduce<Record<string, LifePeriod[]>>((acc, p) => {
    (acc[p.category] ??= []).push(p);
    return acc;
  }, {});
  const categoryOrder = Object.keys(periodsByCategory).sort();
  categoryOrder.forEach((cat) => {
    periodsByCategory[cat].sort((a, b) => a.start_date.localeCompare(b.start_date));
  });

  // Combined view — aggregate periods that share a label (e.g. two "Barcelona"
  // stints, two "Iberia" jobs) into a single summary row per label.
  function combinedStats(list: LifePeriod[]) {
    const durDays = list.reduce((s, p) => {
      const start = new Date(p.start_date).getTime();
      const end = p.end_date ? new Date(p.end_date).getTime() : new Date(todayStr).getTime();
      return s + (end - start) / 86400000;
    }, 0);
    const pctLife = Math.round((durDays / totalLifeDays) * 100 * 10) / 10;
    const pctLived = Math.round((durDays / livedDays) * 100 * 10) / 10;
    const ongoing = list.some((p) => !p.end_date);
    const earliest = list.reduce((m, p) => (p.start_date < m ? p.start_date : m), list[0].start_date);
    const latest = ongoing ? null : list.reduce((m, p) => ((p.end_date ?? "") > m ? (p.end_date ?? "") : m), "");
    return { pctLife, pctLived, ongoing, stints: list.length, earliest, latest, color: list[0].color };
  }

  // For each category, group its periods by label, ordered by earliest start.
  const labelGroupsByCategory: Record<string, [string, LifePeriod[]][]> = {};
  categoryOrder.forEach((cat) => {
    const groups: Record<string, LifePeriod[]> = {};
    periodsByCategory[cat].forEach((p) => { (groups[p.label] ??= []).push(p); });
    labelGroupsByCategory[cat] = Object.entries(groups).sort(
      (a, b) => a[1][0].start_date.localeCompare(b[1][0].start_date)
    );
  });

  // One chip per period name (all stints together), in the order they began
  const labelChips = (() => {
    const groups = new Map<string, LifePeriod[]>();
    periods
      .filter((p) => visibleCategories.size === 0 || visibleCategories.has(p.category))
      .forEach((p) => {
        const k = `${p.category}\u0000${p.label}`;
        groups.set(k, [...(groups.get(k) ?? []), p]);
      });
    return [...groups.values()]
      .map((list) => ({ label: list[0].label, ids: list.map((p) => p.id), color: list[0].color,
                        start: list.reduce((m, p) => (p.start_date < m ? p.start_date : m), list[0].start_date) }))
      .sort((a, b) => a.start.localeCompare(b.start));
  })();

  const focusSummary = (() => {
    if (!focus) return null;
    const list = periods.filter((p) => focus.ids.includes(p.id));
    if (list.length === 0) return null;
    const c = combinedStats(list);
    const days = list.reduce((sum, p) => {
      const end = p.end_date ? new Date(p.end_date).getTime() : new Date(todayStr).getTime();
      return sum + (end - new Date(p.start_date).getTime()) / 86400000;
    }, 0);
    return { ...c, weeks: Math.round(days / 7), years: Math.round((days / 365.25) * 10) / 10 };
  })();

  // Events sorted by date descending (most recent first)
  const sortedEvents = [...events].sort((a, b) => b.event_date.localeCompare(a.event_date));

  return (
    <div className="relative">
      {/* Stats row */}
      <div className="flex gap-6 mb-4 text-xs text-[#52525B]">
        <span><span className="text-[#A1A1AA] font-medium">{currentAge}</span> years old</span>
        <span><span className="text-[#A1A1AA] font-medium">{weeksLived.toLocaleString()}</span> weeks lived</span>
        <span><span className="text-[#A1A1AA] font-medium">{weeksRemaining.toLocaleString()}</span> weeks ahead</span>
      </div>

      {/* The highlighted period, in one line */}
      <div className="min-h-[28px] mb-2">
        {focus && focusSummary && (
          <div className="flex items-center gap-2 text-xs text-[#71717A]">
            <span className="inline-block h-2.5 w-2.5 rounded-sm flex-shrink-0" style={{ background: colorHex(focusSummary.color) }} />
            <span className="text-sm font-medium text-[#FAFAFA] truncate">{focus.label}</span>
            <span className="truncate">
              {focusSummary.earliest.slice(0, 7)} → {focusSummary.latest ? focusSummary.latest.slice(0, 7) : "now"}
              {" · "}{focusSummary.years} yr · {focusSummary.weeks.toLocaleString()} weeks
              {focusSummary.stints > 1 && ` · ${focusSummary.stints} stints`}
              {" · "}{focusSummary.pctLived}% of your life so far
            </span>
            <button onClick={() => setFocus(null)} className="ml-auto text-[#52525B] hover:text-[#A1A1AA] px-1" title="Clear">×</button>
          </div>
        )}
      </div>

      {/* Grid — wider than the page column so the two halves get room */}
      <div className="relative left-1/2 -translate-x-1/2 w-[min(1280px,calc(100vw-3rem))]">
        <LifeGrid
          data={grid}
          visibleCategories={visibleCategories}
          eventsOnly={eventsOnly}
          highlight={focusIds}
          selected={week ? `${week.row}:${week.col}` : null}
          onSelect={(c) => setWeek((w) => (w && w.row === c.row && w.col === c.col ? null : c))}
          selectedYear={year}
          onSelectYear={(a) => { setWeek(null); setYear((y) => (y === a ? null : a)); }}
        />
      </div>
      {!week && year === null && (
        <p className="text-[10px] text-[#52525B] mt-1 text-center">Tap a week for its details · tap an age or a year for that year</p>
      )}

      {/* The year you tapped (an age or calendar year in the gutters) */}
      {year !== null && (
        <YearPanel
          age={year}
          cells={grid.cells}
          maxAge={grid.cells.reduce((m, c) => Math.max(m, c.row), 0)}
          focusLabel={focus?.label ?? null}
          onFocus={(p) => focusLabel(p.label, periods.filter((q) => q.label === p.label && q.category === p.category).map((q) => q.id))}
          onAge={setYear}
          onClose={() => setYear(null)}
        />
      )}

      {/* The week you tapped */}
      {week && (
        <div className="mt-3 rounded-2xl border border-[#27272A] bg-[#0D0D0F] p-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-sm font-medium text-[#FAFAFA]">Age {week.row} · week {week.col}</p>
              <p className="text-xs text-[#71717A]">{week.week_start} → {week.week_end}{week.is_current ? " · this week" : ""}</p>
            </div>
            <div className="flex items-center gap-3">
              <button onClick={() => { setYear(week.row); setWeek(null); }} className="text-xs text-[#A1A1AA] hover:text-[#FAFAFA]">
                Age {week.row} →
              </button>
              {(week.is_past || week.is_current) && (
                <Link href={`/day/${week.week_start}`} className="text-xs text-[#F59E0B] hover:text-[#D97706]">Open the week →</Link>
              )}
              <button onClick={() => setWeek(null)} className="text-[#52525B] hover:text-[#A1A1AA]" title="Close">×</button>
            </div>
          </div>
          {week.periods.length > 0 && (
            <div className="flex flex-wrap gap-1.5 mt-3">
              {week.periods.map((p) => {
                const ids = periods.filter((q) => q.label === p.label && q.category === p.category).map((q) => q.id);
                const on = focus?.label === p.label;
                return (
                  <button key={p.id} onClick={() => focusLabel(p.label, ids)}
                    className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs ${on ? "border-[#F59E0B]/60 text-[#F59E0B]" : "border-[#27272A] text-[#A1A1AA] hover:text-[#FAFAFA]"}`}>
                    <span className="inline-block h-2 w-2 rounded-sm" style={{ background: colorHex(p.color) }} />
                    {p.label}
                    <span className="text-[#52525B]">{p.category}</span>
                  </button>
                );
              })}
            </div>
          )}
          {week.events.length > 0 && (
            <div className="flex flex-col gap-1 mt-3">
              {week.events.map((ev) => (
                <Link key={ev.id} href={`/day/${ev.event_date}`} className="flex items-center gap-2 text-sm text-[#A1A1AA] hover:text-[#FAFAFA]">
                  <span className="inline-block h-2 w-2 rounded-full" style={{ background: EVENT_TYPE_COLORS[ev.type] ?? "#FAFAFA" }} />
                  {ev.label}
                  <span className="text-xs text-[#52525B]">{ev.event_date}</span>
                </Link>
              ))}
            </div>
          )}
          {week.periods.length === 0 && week.events.length === 0 && (
            <p className="text-xs text-[#52525B] mt-2">Nothing marked this week.</p>
          )}
        </div>
      )}

      {/* Legend / filter pills */}
      <LifeLegend
        periods={periods}
        visibleCategories={visibleCategories}
        eventsOnly={eventsOnly}
        onToggleCategory={toggleCategory}
        onToggleEventsOnly={() => setEventsOnly((v) => !v)}
      />

      {/* Every period — tap to highlight it on the grid */}
      {labelChips.length > 0 && (
        <div className="mt-4">
          <p className="text-[10px] uppercase tracking-widest text-[#52525B] mb-2">Periods · tap to highlight</p>
          <div className="flex flex-wrap gap-1.5">
            {labelChips.map((c) => {
              const on = focus?.label === c.label && focus.ids.join() === c.ids.join();
              return (
                <button key={c.ids.join()} onClick={() => focusLabel(c.label, c.ids)}
                  className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition-colors ${
                    on ? "border-[#F59E0B]/60 text-[#F59E0B] bg-[#F59E0B]/10" : "border-[#27272A] text-[#A1A1AA] hover:text-[#FAFAFA]"}`}>
                  <span className="inline-block h-2 w-2 rounded-sm" style={{ background: colorHex(c.color) }} />
                  {c.label}
                  {c.ids.length > 1 && <span className="text-[#52525B]">×{c.ids.length}</span>}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Key */}
      <div className="mt-3 flex flex-wrap gap-4 text-xs text-[#3F3F46]">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-3 w-3 rounded-sm bg-[#27272A]" /> past
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-3 w-3 rounded-sm bg-[#F59E0B]" /> now
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-3 w-3 rounded-sm bg-[#18181B] opacity-60" /> future
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rounded-full bg-white" /> event
        </span>
      </div>

      {/* Archive: periods + events */}
      {(periods.length > 0 || events.length > 0) && (
        <div className="mt-8">
          <button
            onClick={() => setShowArchive((v) => !v)}
            className="text-xs text-[#52525B] hover:text-[#A1A1AA] transition-colors mb-4 uppercase tracking-widest"
          >
            {showArchive ? "▾" : "▸"} Archive ({periods.length} periods · {events.length} events)
          </button>

          {showArchive && (
            <div className="flex flex-col gap-6">
              {/* View toggle: chronological vs combined-by-name */}
              {periods.length > 0 && (
                <div className="inline-flex self-start rounded-lg border border-[#27272A] p-0.5 bg-[#09090B] -mb-2">
                  <button
                    onClick={() => setMergeByLabel(false)}
                    className={`px-3 py-1 text-xs rounded-md transition-colors ${!mergeByLabel ? "bg-[#27272A] text-[#FAFAFA]" : "text-[#52525B] hover:text-[#A1A1AA]"}`}
                  >
                    Chronological
                  </button>
                  <button
                    onClick={() => setMergeByLabel(true)}
                    className={`px-3 py-1 text-xs rounded-md transition-colors ${mergeByLabel ? "bg-[#27272A] text-[#FAFAFA]" : "text-[#52525B] hover:text-[#A1A1AA]"}`}
                  >
                    Combined by name
                  </button>
                </div>
              )}

              {/* Combined-by-name view: one aggregated row per label */}
              {mergeByLabel && categoryOrder.map((cat) => (
                <div key={cat}>
                  <p className="text-xs text-[#52525B] uppercase tracking-widest mb-2">{cat}</p>
                  <div className="flex flex-col gap-1.5">
                    {labelGroupsByCategory[cat].map(([label, list]) => {
                      const { pctLife, pctLived, ongoing, stints, earliest, latest, color } = combinedStats(list);
                      return (
                        <div key={label} onClick={() => focusAndShow(label, list.map((p) => p.id))}
                          className={`flex items-center gap-3 px-3 py-2.5 rounded-lg border bg-[#0D0D0F] cursor-pointer ${focus?.label === label ? "border-[#F59E0B]/50" : "border-[#18181B] hover:border-[#27272A]"}`}>
                          <span className="inline-block h-3 w-3 rounded-sm flex-shrink-0" style={{ background: colorHex(color) }} />
                          <div className="flex-1 min-w-0">
                            <p className="text-sm text-[#A1A1AA] truncate">
                              {label}
                              {stints > 1 && <span className="text-[#52525B] font-normal"> · {stints} stints</span>}
                            </p>
                            <p className="text-xs text-[#3F3F46]">
                              {earliest} → {latest ?? "ongoing"}
                            </p>
                            <p className="text-xs text-[#52525B] mt-0.5">
                              <span className="text-[#71717A]">{pctLife}%</span> of 100yr life
                              <span className="mx-1.5 text-[#27272A]">·</span>
                              <span className="text-[#71717A]">{pctLived}%</span> of life so far
                              {ongoing && <span className="text-[#3F3F46]"> · ongoing</span>}
                            </p>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}

              {/* Periods grouped by category */}
              {!mergeByLabel && categoryOrder.map((cat) => (
                <div key={cat}>
                  <p className="text-xs text-[#52525B] uppercase tracking-widest mb-2">{cat}</p>
                  <div className="flex flex-col gap-1.5">
                    {periodsByCategory[cat].map((p) => {
                      const { pctLife, pctLived, ongoing } = periodStats(p);
                      return (
                      <div
                        key={p.id}
                        onClick={() => focusAndShow(p.label, [p.id])}
                        className={`flex items-center gap-3 px-3 py-2.5 rounded-lg border bg-[#0D0D0F] cursor-pointer ${focus?.ids.length === 1 && focus.ids[0] === p.id ? "border-[#F59E0B]/50" : "border-[#18181B] hover:border-[#27272A]"}`}
                      >
                        <span
                          className="inline-block h-3 w-3 rounded-sm flex-shrink-0"
                          style={{ background: colorHex(p.color) }}
                        />
                        <div className="flex-1 min-w-0">
                          <p className="text-sm text-[#A1A1AA] truncate">{p.label}</p>
                          <p className="text-xs text-[#3F3F46]">
                            {p.start_date} → {p.end_date ?? "ongoing"}
                          </p>
                          <p className="text-xs text-[#52525B] mt-0.5">
                            <span className="text-[#71717A]">{pctLife}%</span> of 100yr life
                            <span className="mx-1.5 text-[#27272A]">·</span>
                            <span className="text-[#71717A]">{pctLived}%</span> of life so far
                            {ongoing && <span className="text-[#3F3F46]"> · ongoing</span>}
                          </p>
                        </div>
                        <button
                          onClick={(e) => { e.stopPropagation(); setEditingPeriod(p); setPeriodSheetOpen(true); }}
                          className="text-[#3F3F46] hover:text-[#A1A1AA] transition-colors p-1"
                          title="Edit"
                        >
                          <Pencil size={13} />
                        </button>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            if (confirm(`Delete "${p.label}"?`)) deletePeriod(p.id);
                          }}
                          className="text-[#3F3F46] hover:text-red-500 transition-colors p-1"
                          title="Delete"
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    );
                    })}
                  </div>
                </div>
              ))}

              {/* Events */}
              {events.length > 0 && (
                <div>
                  <p className="text-xs text-[#52525B] uppercase tracking-widest mb-2">Events</p>
                  <div className="flex flex-col gap-1.5">
                    {sortedEvents.map((ev) => (
                      <div
                        key={ev.id}
                        className="flex items-center gap-3 px-3 py-2.5 rounded-lg border border-[#18181B] bg-[#0D0D0F]"
                      >
                        <span
                          className="inline-block h-2 w-2 rounded-full flex-shrink-0"
                          style={{ background: EVENT_TYPE_COLORS[ev.type] ?? "#FAFAFA" }}
                        />
                        <div className="flex-1 min-w-0">
                          <p className="text-sm text-[#A1A1AA] truncate">{ev.label}</p>
                          <p className="text-xs text-[#3F3F46]">
                            {ev.event_date}
                            <span className="text-[#27272A]"> · {ev.type}</span>
                          </p>
                          {ev.notes && (
                            <p className="text-xs text-[#52525B] mt-0.5 italic truncate">{ev.notes}</p>
                          )}
                        </div>
                        <button
                          onClick={() => { setEditingEvent(ev); setEventSheetOpen(true); }}
                          className="text-[#3F3F46] hover:text-[#A1A1AA] transition-colors p-1"
                          title="Edit"
                        >
                          <Pencil size={13} />
                        </button>
                        <button
                          onClick={() => {
                            if (confirm(`Delete "${ev.label}"?`)) deleteEvent(ev.id);
                          }}
                          className="text-[#3F3F46] hover:text-red-500 transition-colors p-1"
                          title="Delete"
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* FAB */}
      <div className="fixed bottom-20 right-4 z-30 flex flex-col items-end gap-2">
        {fabOpen && (
          <>
            <button
              onClick={() => { setFabOpen(false); setEditingPeriod(null); setPeriodSheetOpen(true); }}
              className="flex items-center gap-2 bg-[#18181B] border border-[#27272A] text-[#A1A1AA] text-sm px-4 py-2.5 rounded-full shadow-lg hover:text-[#FAFAFA] transition-colors"
            >
              <CalendarPlus size={15} />
              Add period
            </button>
            <button
              onClick={() => { setFabOpen(false); setEditingEvent(null); setEventSheetOpen(true); }}
              className="flex items-center gap-2 bg-[#18181B] border border-[#27272A] text-[#A1A1AA] text-sm px-4 py-2.5 rounded-full shadow-lg hover:text-[#FAFAFA] transition-colors"
            >
              <Plus size={15} />
              Add event
            </button>
          </>
        )}

        <button
          onClick={() => setFabOpen((v) => !v)}
          className={`flex items-center justify-center w-12 h-12 rounded-full shadow-xl transition-all ${
            fabOpen
              ? "bg-[#27272A] text-[#A1A1AA] rotate-45"
              : "bg-[#F59E0B] text-[#09090B] hover:bg-[#D97706]"
          }`}
          title="Add"
        >
          <Plus size={20} />
        </button>
      </div>

      {fabOpen && (
        <div className="fixed inset-0 z-20" onClick={() => setFabOpen(false)} />
      )}

      <AddPeriodSheet
        isOpen={periodSheetOpen}
        editing={editingPeriod}
        existingCategories={[...new Set(periods.map((p) => p.category))]}
        onClose={() => { setPeriodSheetOpen(false); setEditingPeriod(null); }}
      />
      <AddEventSheet
        isOpen={eventSheetOpen}
        editing={editingEvent}
        onClose={() => { setEventSheetOpen(false); setEditingEvent(null); }}
      />
    </div>
  );
}
