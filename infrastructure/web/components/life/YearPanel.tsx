"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { differenceInCalendarDays, format, parseISO } from "date-fns";
import { Activity, BookOpen, ChevronLeft, ChevronRight, Plane, Smile, Sparkles, Utensils, X, type LucideIcon } from "lucide-react";
import { api, activityIcon, type LifeEvent, type LifePeriod, type LifeWeekCell, type LifeYear } from "@/lib/api";
import { colorHex } from "@/components/LifeGrid";

const d = (iso: string) => format(parseISO(iso), "d MMM yyyy");
const TRIPS_SHOWN = 5;

/** A figure with a coloured icon — the colours are the same --viz tokens the charts use. */
function Fig({ icon: Icon, color, value, unit, label }: {
  icon: LucideIcon; color: string; value: React.ReactNode; unit?: string; label: React.ReactNode;
}) {
  return (
    <div className="flex items-start gap-2.5 min-w-0">
      <span className="mt-0.5 w-7 h-7 rounded-lg flex items-center justify-center shrink-0"
            style={{ background: `color-mix(in srgb, ${color} 16%, transparent)`, color }}>
        <Icon size={14} />
      </span>
      <div className="min-w-0">
        <p className="text-lg font-semibold tabular-nums leading-tight">
          {value}{unit && <span className="text-xs font-normal text-[#71717A] ml-1">{unit}</span>}
        </p>
        <p className="text-xs text-[#71717A] truncate">{label}</p>
      </div>
    </div>
  );
}

/** The year's periods as bars across it — where each one starts and ends inside these twelve months. */
function Timeline({ periods, start, end, focusLabel, onFocus }: {
  periods: LifePeriod[]; start: string; end: string; focusLabel: string | null; onFocus: (p: LifePeriod) => void;
}) {
  const total = Math.max(1, differenceInCalendarDays(parseISO(end), parseISO(start)) + 1);
  const pos = (iso: string) => Math.min(1, Math.max(0, differenceInCalendarDays(parseISO(iso), parseISO(start)) / total));
  return (
    <div className="space-y-1.5">
      {periods.map((p) => {
        const a = pos(p.start_date);
        const b = p.end_date ? pos(p.end_date) : 1;
        const on = focusLabel === p.label;
        return (
          <button key={p.id} onClick={() => onFocus(p)} className="w-full flex items-center gap-3 group text-left">
            <span className={`w-36 shrink-0 text-xs truncate ${on ? "text-[#F59E0B]" : "text-[#A1A1AA] group-hover:text-[#FAFAFA]"}`}>
              {p.label}
            </span>
            <span className="relative flex-1 h-2 rounded-full bg-[#18181B]">
              <span className="absolute inset-y-0 rounded-full" style={{
                left: `${a * 100}%`, width: `${Math.max(2, (b - a) * 100)}%`, background: colorHex(p.color),
                opacity: focusLabel && !on ? 0.35 : 1,
              }} />
            </span>
          </button>
        );
      })}
    </div>
  );
}

function tripName(t: NonNullable<LifeYear["trips"]>["list"][number]) {
  if (t.named && t.name) return t.name;
  if (t.cities?.length) return t.cities.join(", ");
  return t.name ?? "Trip";
}

/** One row of the grid — birthday to birthday: its periods, events and what Daybook recorded. */
export function YearPanel({ age, cells, maxAge, focusLabel, onFocus, onAge, onClose }: {
  age: number;
  cells: LifeWeekCell[];
  maxAge: number;
  focusLabel: string | null;
  onFocus: (p: LifePeriod) => void;
  onAge: (age: number) => void;
  onClose: () => void;
}) {
  const { data: y, isLoading } = useQuery({ queryKey: ["life-year", age], queryFn: () => api.lifeYear(age) });
  const [allTrips, setAllTrips] = useState(false);

  const row = cells.filter((c) => c.row === age);
  const periods = [...new Map(row.flatMap((c) => c.periods).map((p) => [p.id, p])).values()]
    .sort((a, b) => a.start_date.localeCompare(b.start_date));
  const events: LifeEvent[] = [...new Map(row.flatMap((c) => c.events).map((e) => [e.id, e])).values()]
    .sort((a, b) => a.event_date.localeCompare(b.event_date));
  const start = y?.start ?? row[0]?.week_start;
  const end = y?.end ?? row[row.length - 1]?.week_end;
  const nav = "p-1 text-[#52525B] hover:text-[#A1A1AA] disabled:opacity-30";
  const trips = y?.trips ? (allTrips ? y.trips.list : [...y.trips.list].sort((a, b) => b.nights - a.nights).slice(0, TRIPS_SHOWN)
    .sort((a, b) => a.start.localeCompare(b.start))) : [];
  const hasFigures = y && (y.mood || y.trips || y.sport || y.flights || y.restaurants || y.books);

  return (
    <div className="mt-3 rounded-2xl border border-[#27272A] bg-[#0D0D0F] p-5 space-y-6">
      {/* Header: the year, its dates, and its Wrapped */}
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[10px] uppercase tracking-[0.2em] text-[#71717A]">
            {y?.state === "now" ? "This year, so far" : y?.state === "ahead" ? "Still ahead" : `${start?.slice(0, 4)}–${end?.slice(0, 4)}`}
          </p>
          <p className="text-2xl font-semibold tracking-tight mt-0.5">Age {age}</p>
          {start && end && <p className="text-xs text-[#71717A] mt-0.5">{d(start)} – {d(end)}</p>}
        </div>
        <div className="flex flex-col items-end gap-2 shrink-0">
          <div className="flex items-center">
            <button className={nav} disabled={age <= 0} onClick={() => onAge(age - 1)} title="Year before"><ChevronLeft size={16} /></button>
            <button className={nav} disabled={age >= maxAge} onClick={() => onAge(age + 1)} title="Year after"><ChevronRight size={16} /></button>
            <button className={`${nav} ml-1`} onClick={onClose} title="Close"><X size={16} /></button>
          </div>
          {y && y.state !== "ahead" && hasFigures && (
            <Link href={`/wrapped/${encodeURIComponent(`birthday:${age}`)}`}
                  className="inline-flex items-center gap-1.5 text-xs bg-[#F59E0B]/10 border border-[#F59E0B]/30 text-[#F59E0B] hover:bg-[#F59E0B]/20 rounded-lg px-3 py-1.5 transition-colors">
              <Sparkles size={13} /> Play the Wrapped
            </Link>
          )}
        </div>
      </div>

      {isLoading && <div className="h-24 rounded-xl bg-[#18181B] animate-pulse" />}

      {/* The year in figures */}
      {hasFigures && y && (
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-x-4 gap-y-4">
          {y.mood && <Fig icon={Smile} color="var(--viz-mood)" value={y.mood.avg} unit="/10" label={`mood · ${y.mood.days} days`} />}
          {y.sport && <Fig icon={Activity} color="var(--viz-i4)" value={y.sport.hours} unit="h"
                           label={`${y.sport.activities} activities · ${y.sport.km.toLocaleString("en-GB")} km`} />}
          {y.trips && <Fig icon={Plane} color="var(--viz-spd)" value={y.trips.count} unit="trips"
                           label={`${y.trips.nights} nights · ${y.trips.countries.length} countries`} />}
          {y.flights && <Fig icon={Plane} color="var(--viz-alt)" value={y.flights.flown + y.flights.passenger} unit="flights"
                             label={[y.flights.flown && `${y.flights.flown} flown`, y.flights.passenger && `${y.flights.passenger} as passenger`]
                               .filter(Boolean).join(" · ")} />}
          {y.restaurants != null && <Fig icon={Utensils} color="var(--viz-mid)" value={y.restaurants} label="places to eat" />}
          {y.books && <Fig icon={BookOpen} color="var(--viz-cad)" value={y.books.length} label={y.books.length === 1 ? "book" : "books"} />}
        </div>
      )}

      {/* Where life was: the periods across the year */}
      {periods.length > 0 && start && end && (
        <section>
          <p className="text-[10px] uppercase tracking-widest text-[#52525B] mb-2">Periods</p>
          <Timeline periods={periods} start={start} end={end} focusLabel={focusLabel} onFocus={onFocus} />
          <div className="flex justify-between text-[10px] text-[#52525B] mt-1 pl-[9.75rem]">
            <span>{format(parseISO(start), "MMM yy")}</span><span>{format(parseISO(end), "MMM yy")}</span>
          </div>
        </section>
      )}

      {/* Moments */}
      {events.length > 0 && (
        <section>
          <p className="text-[10px] uppercase tracking-widest text-[#52525B] mb-2">Moments</p>
          <div className="relative pl-4 space-y-2 before:absolute before:left-[3px] before:top-1.5 before:bottom-1.5 before:w-px before:bg-[#27272A]">
            {events.map((ev) => (
              <Link key={ev.id} href={`/day/${ev.event_date}`} className="relative flex items-baseline gap-3 group">
                <span className="absolute -left-4 top-1.5 w-[7px] h-[7px] rounded-full bg-[#F59E0B]" />
                <span className="text-xs text-[#71717A] tabular-nums w-12 shrink-0">{format(parseISO(ev.event_date), "d MMM")}</span>
                <span className="text-sm text-[#FAFAFA] group-hover:underline">{ev.label}</span>
              </Link>
            ))}
          </div>
        </section>
      )}

      {/* Trips */}
      {y?.trips && (
        <section>
          <div className="flex items-baseline justify-between mb-2">
            <p className="text-[10px] uppercase tracking-widest text-[#52525B]">
              {allTrips ? "Trips" : y.trips.count > TRIPS_SHOWN ? `Longest trips · ${TRIPS_SHOWN} of ${y.trips.count}` : "Trips"}
            </p>
            {y.trips.count > TRIPS_SHOWN && (
              <button onClick={() => setAllTrips(!allTrips)} className="text-xs text-[#F59E0B] hover:underline">
                {allTrips ? "Show fewer" : `All ${y.trips.count}`}
              </button>
            )}
          </div>
          {y.trips.countries.length > 0 && (
            <div className="flex flex-wrap gap-1.5 mb-3">
              {y.trips.countries.map((c) => (
                <span key={c} className="text-xs px-2 py-0.5 rounded-full bg-[#18181B] text-[#A1A1AA]">{c}</span>
              ))}
            </div>
          )}
          <div className="divide-y divide-[#18181B]">
            {trips.map((t) => (
              <Link key={t.start} href={`/explore/trip/${t.start}/${t.end}`}
                    className="flex items-center gap-3 py-2 group">
                <span className="text-xs text-[#71717A] tabular-nums w-12 shrink-0">{format(parseISO(t.start), "d MMM")}</span>
                <span className="text-sm text-[#FAFAFA] truncate flex-1 group-hover:underline">{tripName(t)}</span>
                <span className="flex items-center gap-2 shrink-0">
                  <span className="h-1.5 rounded-full bg-[var(--viz-spd)]" style={{ width: Math.min(80, 6 + t.nights * 5) }} />
                  <span className="text-xs text-[#71717A] tabular-nums w-14 text-right">{t.nights} {t.nights === 1 ? "night" : "nights"}</span>
                </span>
              </Link>
            ))}
          </div>
        </section>
      )}

      {/* Sport and books, as one quiet line each */}
      {(y?.sport?.top.length || y?.books) && (
        <section className="space-y-2">
          {y?.sport && y.sport.top.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {y.sport.top.map((t) => (
                <span key={t.type} className="text-xs px-2 py-0.5 rounded-full bg-[#18181B] text-[#A1A1AA]">
                  {activityIcon(t.type)} {t.count} {t.type.replace(/_/g, " ")}
                </span>
              ))}
            </div>
          )}
          {y?.books && (
            <p className="text-xs text-[#71717A]">
              <BookOpen size={12} className="inline -mt-0.5 mr-1" />
              {y.books.map((b) => b.title).join(" · ")}
            </p>
          )}
        </section>
      )}

      {y && y.state !== "ahead" && !hasFigures && events.length === 0 && (
        <p className="text-xs text-[#52525B]">Daybook has nothing recorded for this year yet.</p>
      )}
    </div>
  );
}
