"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { format, parseISO } from "date-fns";
import { api, activityIcon, type LifeEvent, type LifePeriod, type LifeWeekCell } from "@/lib/api";
import { Stat, Stats } from "@/components/ui/kit";
import { colorHex } from "@/components/LifeGrid";

const d = (iso: string) => format(parseISO(iso), "d MMM yyyy");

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

  const row = cells.filter((c) => c.row === age);
  const periods = [...new Map(row.flatMap((c) => c.periods).map((p) => [p.id, p])).values()]
    .sort((a, b) => a.start_date.localeCompare(b.start_date));
  const events: LifeEvent[] = [...new Map(row.flatMap((c) => c.events).map((e) => [e.id, e])).values()]
    .sort((a, b) => a.event_date.localeCompare(b.event_date));
  const nav = "text-[#52525B] hover:text-[#A1A1AA] px-1 disabled:opacity-30";

  return (
    <div className="mt-3 rounded-2xl border border-[#27272A] bg-[#0D0D0F] p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium text-[#FAFAFA]">
            Age {age}
            {y && <span className="text-[#71717A] font-normal"> · {y.start.slice(0, 4)}–{y.end.slice(0, 4)}</span>}
          </p>
          {y && (
            <p className="text-xs text-[#71717A]">
              {d(y.start)} → {d(y.end)}
              {y.state === "now" && " · this year, so far"}
              {y.state === "ahead" && " · still ahead"}
            </p>
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <button className={nav} disabled={age <= 0} onClick={() => onAge(age - 1)} title="Year before">‹</button>
          <button className={nav} disabled={age >= maxAge} onClick={() => onAge(age + 1)} title="Year after">›</button>
          <button className={`${nav} ml-1`} onClick={onClose} title="Close">×</button>
        </div>
      </div>

      {periods.length > 0 && (
        <div className="flex flex-wrap gap-1.5 mt-3">
          {periods.map((p) => (
            <button key={p.id} onClick={() => onFocus(p)}
              className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs ${focusLabel === p.label
                ? "border-[#F59E0B]/60 text-[#F59E0B]" : "border-[#27272A] text-[#A1A1AA] hover:text-[#FAFAFA]"}`}>
              <span className="inline-block h-2 w-2 rounded-sm" style={{ background: colorHex(p.color) }} />
              {p.label}
              <span className="text-[#52525B]">{p.category}</span>
            </button>
          ))}
        </div>
      )}

      {isLoading && <p className="text-xs text-[#52525B] mt-3">Reading the year…</p>}

      {y && y.state !== "ahead" && (y.mood || y.trips || y.sport || y.flights || y.restaurants) && (
        <div className="mt-3">
          <Stats cols={4}>
            {y.mood && <Stat label="Mood" value={y.mood.avg} unit="/10" sub={`${y.mood.days} days logged`} />}
            {y.trips && <Stat label="Trips" value={y.trips.count} sub={`${y.trips.nights} nights away`} />}
            {y.sport && <Stat label="Sport" value={y.sport.hours} unit="h"
                              sub={`${y.sport.activities} activities · ${y.sport.km.toLocaleString()} km`} />}
            {y.flights && <Stat label="Flights" value={y.flights.flown + y.flights.passenger}
                                sub={[y.flights.flown && `${y.flights.flown} flown`, y.flights.passenger && `${y.flights.passenger} as passenger`]
                                  .filter(Boolean).join(" · ")} />}
            {y.restaurants != null && <Stat label="Restaurants" value={y.restaurants} />}
          </Stats>
        </div>
      )}

      {y?.trips && (
        <div className="mt-3">
          <p className="text-[10px] uppercase tracking-widest text-[#52525B] mb-1.5">
            Trips{y.trips.countries.length > 0 && ` · ${y.trips.countries.join(", ")}`}
          </p>
          <div className="flex flex-col divide-y divide-[#18181B]">
            {y.trips.list.map((t) => (
              <Link key={t.start} href={`/explore/trip/${t.start}/${t.end}`}
                className="flex items-center justify-between gap-3 py-1.5 text-sm text-[#A1A1AA] hover:text-[#FAFAFA]">
                <span className="truncate">{t.name ?? "Trip"}</span>
                <span className="text-xs text-[#52525B] shrink-0">{format(parseISO(t.start), "d MMM")} · {t.nights} n</span>
              </Link>
            ))}
          </div>
        </div>
      )}

      {y?.sport && y.sport.top.length > 0 && (
        <p className="text-xs text-[#71717A] mt-3">
          {y.sport.top.map((t) => `${activityIcon(t.type)} ${t.count} ${t.type.replace(/_/g, " ")}`).join("  ·  ")}
        </p>
      )}

      {events.length > 0 && (
        <div className="mt-3">
          <p className="text-[10px] uppercase tracking-widest text-[#52525B] mb-1.5">Events</p>
          <div className="flex flex-col gap-1">
            {events.map((ev) => (
              <Link key={ev.id} href={`/day/${ev.event_date}`} className="flex items-center gap-2 text-sm text-[#A1A1AA] hover:text-[#FAFAFA]">
                <span className="text-xs text-[#52525B] tabular-nums w-14 shrink-0">{format(parseISO(ev.event_date), "d MMM")}</span>
                {ev.label}
              </Link>
            ))}
          </div>
        </div>
      )}

      {y?.books && (
        <div className="mt-3">
          <p className="text-[10px] uppercase tracking-widest text-[#52525B] mb-1.5">Books finished</p>
          <p className="text-sm text-[#A1A1AA]">
            {y.books.map((b) => b.title).join(" · ")}
          </p>
        </div>
      )}

      {y && y.state !== "ahead" && !y.mood && !y.trips && !y.sport && !y.flights && !y.restaurants && !y.books
        && events.length === 0 && (
        <p className="text-xs text-[#52525B] mt-3">Daybook has nothing recorded for this year yet.</p>
      )}
    </div>
  );
}
