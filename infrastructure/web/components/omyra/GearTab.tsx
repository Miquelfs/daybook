"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { format, parseISO } from "date-fns";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis } from "recharts";
import { Bike as BikeIcon, Plus } from "lucide-react";
import { ActionButton, Block, Chip, Empty, Panel, Pill, Skeleton, Stat, Stats, Toggle } from "@/components/ui/kit";
import { BIKE_KINDS, bikeColor, gearApi, type Bike, type BikeStats } from "@/lib/gear-api";

const n = (v: number | null | undefined, d = 0) => (v == null ? "—" : v.toLocaleString("en-GB", { maximumFractionDigits: d }));
const day = (s: string) => format(parseISO(s), "d MMM yyyy");
const input = "w-full bg-[#18181B] border border-[#27272A] rounded-lg px-3 py-2 text-sm text-[#FAFAFA] placeholder:text-[#3F3F46] focus:outline-none focus:border-[#52525B]";

function window_(b: Bike) {
  if (b.used_from && b.used_to) return `${day(b.used_from)} – ${day(b.used_to)}`;
  if (b.used_from) return `since ${day(b.used_from)}`;
  if (b.used_to) return `until ${day(b.used_to)}`;
  return b.retired ? "no dates — only rides you pick" : "no dates — every ride no other bike's dates cover";
}

/** Add or edit a bike. Its dates decide which rides are on it (a narrower window beats a wider one). */
function BikeForm({ bike, onDone }: { bike?: Bike; onDone: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState<Partial<Bike>>(bike ?? { kind: "road", color: "#7C3AED" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof Bike) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setF({ ...f, [k]: e.target.value });

  async function save() {
    setBusy(true);
    setErr(null);
    const body = {
      ...f,
      year: f.year ? Number(f.year) : null,
      weight_kg: f.weight_kg ? Number(String(f.weight_kg).replace(",", ".")) : null,
      used_from: f.used_from || "", used_to: f.used_to || "",
    };
    try {
      if (bike) await gearApi.edit(bike.id, body); else await gearApi.add(body);
      qc.invalidateQueries({ queryKey: ["gear"] });
      onDone();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!bike || !confirm(`Delete ${bike.name}? Its rides go back to whichever bike's dates cover them.`)) return;
    await gearApi.remove(bike.id);
    qc.invalidateQueries({ queryKey: ["gear"] });
    onDone();
  }

  const field = (label: string, el: React.ReactNode) => (
    <label className="block"><span className="text-[10px] uppercase tracking-widest text-[#52525B]">{label}</span><div className="mt-1">{el}</div></label>
  );

  return (
    <Panel className="p-4 space-y-3">
      <div className="grid grid-cols-2 gap-3">
        {field("Name", <input className={input} value={f.name ?? ""} onChange={set("name")} placeholder="Pinarello Razha" />)}
        {field("Colour", <input type="color" className="h-9 w-full rounded-lg bg-[#18181B] border border-[#27272A]" value={f.color ?? "#7C3AED"} onChange={set("color")} />)}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {BIKE_KINDS.map((k) => <Pill key={k} on={f.kind === k} onClick={() => setF({ ...f, kind: k })}>{k}</Pill>)}
      </div>
      <div className="grid grid-cols-3 gap-3">
        {field("Brand", <input className={input} value={f.brand ?? ""} onChange={set("brand")} />)}
        {field("Model", <input className={input} value={f.model ?? ""} onChange={set("model")} />)}
        {field("Year", <input className={input} inputMode="numeric" value={f.year ?? ""} onChange={set("year")} />)}
        {field("Weight (kg)", <input className={input} inputMode="decimal" value={f.weight_kg ?? ""} onChange={set("weight_kg")} placeholder="8.2" />)}
        {field("Frame size", <input className={input} value={f.frame_size ?? ""} onChange={set("frame_size")} placeholder="54" />)}
        {field("Groupset", <input className={input} value={f.groupset ?? ""} onChange={set("groupset")} placeholder="105 Di2" />)}
        {field("Tyres", <input className={input} value={f.tyres ?? ""} onChange={set("tyres")} placeholder="28 mm" />)}
        {field("Ridden from", <input type="date" className={input} value={f.used_from ?? ""} onChange={set("used_from")} />)}
        {field("Ridden until", <input type="date" className={input} value={f.used_to ?? ""} onChange={set("used_to")} />)}
      </div>
      {field("Notes", <textarea className={`${input} resize-none`} rows={2} value={f.notes ?? ""} onChange={set("notes")} />)}
      <p className="text-xs text-[#52525B]">
        Rides between these dates are on this bike unless you pick another on the ride. A shorter span wins — a rental for a trip
        beats the everyday bike. With no dates, it takes every ride no other bike&apos;s dates cover. Its weight (+ bottles and
        tools) feeds the estimated power.
      </p>
      <div className="flex items-center justify-between gap-3">
        <Toggle on={!!f.retired} onChange={(on) => setF({ ...f, retired: on ? 1 : 0 })} label="Retired" />
        <div className="flex items-center gap-3">
          {bike && <button onClick={remove} className="text-xs text-rose-400 hover:underline">Delete</button>}
          <button onClick={onDone} className="text-xs text-[#71717A] hover:text-[#FAFAFA]">Cancel</button>
          <ActionButton onClick={() => !busy && (f.name ?? "").trim() && save()}>{busy ? "Saving…" : bike ? "Save" : "Add bike"}</ActionButton>
        </div>
      </div>
      {err && <p className="text-xs text-rose-400">{err}</p>}
    </Panel>
  );
}

function Rides({ bikeId }: { bikeId: number }) {
  const { data, isLoading } = useQuery({ queryKey: ["gear", "rides", bikeId], queryFn: () => gearApi.rides(bikeId) });
  if (isLoading) return <Skeleton h={120} />;
  if (!data?.length) return <Empty>No rides yet.</Empty>;
  return (
    <div className="divide-y divide-[#18181B]">
      {data.map((r) => (
        <Link key={r.id} href={`/activity/${encodeURIComponent(r.id)}`} className="flex items-baseline gap-3 py-2 text-sm group">
          <span className="text-xs text-[#71717A] tabular-nums w-20 shrink-0">{format(parseISO(r.date), "d MMM yy")}</span>
          <span className="flex-1 min-w-0 truncate group-hover:underline">{r.name ?? r.type}
            <span className="text-xs text-[#52525B]"> · {r.where}{r.picked ? " · picked" : ""}</span></span>
          <span className="text-xs text-[#71717A] tabular-nums shrink-0">{r.km} km · {n(r.speed, 1)} km/h</span>
        </Link>
      ))}
    </div>
  );
}

function BikeCard({ b }: { b: BikeStats }) {
  const [edit, setEdit] = useState(false);
  const [rides, setRides] = useState(false);
  if (edit) return <BikeForm bike={b} onDone={() => setEdit(false)} />;
  const c = bikeColor(b);
  const specs = [b.brand && b.model ? `${b.brand} ${b.model}` : b.brand || b.model, b.year, b.weight_kg && `${b.weight_kg} kg`,
    b.frame_size && `size ${b.frame_size}`, b.groupset, b.tyres].filter(Boolean).join(" · ");
  return (
    <Panel className={`overflow-hidden ${b.retired ? "opacity-75" : ""}`}>
      <div className="flex">
        <div className="w-1.5 shrink-0" style={{ background: c }} />
        <div className="flex-1 min-w-0 p-4 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="text-base font-medium flex items-center gap-2">
                <BikeIcon size={16} style={{ color: c }} />{b.name}
                <span className="text-[10px] uppercase tracking-widest text-[#71717A] font-normal">{b.kind}{b.retired ? " · retired" : ""}</span>
              </p>
              {specs && <p className="text-xs text-[#A1A1AA] mt-0.5">{specs}</p>}
              <p className="text-xs text-[#52525B] mt-0.5">{window_(b)}{b.picked ? ` · ${b.picked} picked by hand` : ""}</p>
            </div>
            <button onClick={() => setEdit(true)} className="text-xs text-[#71717A] hover:text-[#FAFAFA] shrink-0">Edit</button>
          </div>

          {b.rides > 0 ? (
            <>
              <Stats cols={4}>
                <Stat label="Distance" value={n(b.km)} unit="km" sub={`${b.rides} rides`} />
                <Stat label="Time" value={n(b.hours)} unit="h" sub={b.first && b.last ? `${format(parseISO(b.first), "MMM yy")} – ${format(parseISO(b.last), "MMM yy")}` : undefined} />
                <Stat label="Climbing" value={n(b.climb_m)} unit="m" sub={b.climb_m > 8849 ? `${(b.climb_m / 8849).toFixed(1)}× Everest` : undefined} />
                <Stat label="Speed" value={n(b.speed, 1)} unit="km/h" sub={b.avg_hr ? `avg HR ${b.avg_hr}` : undefined} />
              </Stats>
              {b.months.length > 1 && (
                <ResponsiveContainer width="100%" height={70}>
                  <BarChart data={b.months} margin={{ top: 2, right: 0, bottom: 0, left: 0 }}>
                    <XAxis dataKey="month" hide />
                    <Tooltip cursor={{ fill: "var(--viz-grid)", opacity: 0.4 }}
                             contentStyle={{ background: "#09090B", border: "1px solid #27272A", borderRadius: 8, fontSize: 12 }}
                             labelFormatter={(m) => format(parseISO(`${m}-01`), "MMMM yyyy")} formatter={(v) => [`${v} km`, "Ridden"]} />
                    <Bar dataKey="km" fill={c} radius={[2, 2, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              )}
              <div className="flex flex-wrap items-center gap-1.5">
                {b.places.map((p) => <Chip key={p.name}>{p.name} · {n(p.km)} km</Chip>)}
              </div>
              <div className="flex items-center justify-between gap-3 text-xs">
                {b.longest && (
                  <Link href={`/activity/${encodeURIComponent(b.longest.id)}`} className="text-[#A1A1AA] hover:text-[#FAFAFA] truncate">
                    Longest: {b.longest.name ?? "ride"} · {b.longest.km} km · {format(parseISO(b.longest.date), "d MMM yy")}
                  </Link>
                )}
                <button onClick={() => setRides(!rides)} className="text-[#F59E0B] hover:underline shrink-0">{rides ? "Hide rides" : "Rides →"}</button>
              </div>
              {rides && <Rides bikeId={b.id} />}
            </>
          ) : <Empty>No rides on it yet.</Empty>}
        </div>
      </div>
    </Panel>
  );
}

/** Speed by bike — same rider, so terrain, weather and fitness matter as much as the bike. */
function Compare({ bikes }: { bikes: BikeStats[] }) {
  const rows = bikes.filter((b) => b.rides > 0 && b.speed);
  if (rows.length < 2) return null;
  const max = Math.max(...rows.map((b) => b.speed ?? 0));
  return (
    <Block title="Speed by bike" note="Outdoor rides · flat < 8 m climbing per km, hilly ≥ 15 m/km (rides ≥ 20 km). Same you, different days and roads.">
      <Panel className="p-4">
        <div className="grid grid-cols-[1fr_auto_auto_auto] gap-x-4 gap-y-2.5 items-center text-sm">
          <span /><span className="text-[10px] uppercase tracking-widest text-[#52525B] text-right">All</span>
          <span className="text-[10px] uppercase tracking-widest text-[#52525B] text-right">Flat</span>
          <span className="text-[10px] uppercase tracking-widest text-[#52525B] text-right">Hilly</span>
          {rows.map((b) => (
            <div key={b.id} className="contents">
              <div className="min-w-0">
                <p className="truncate">{b.name}</p>
                <div className="h-1.5 rounded-full mt-1" style={{ width: `${((b.speed ?? 0) / max) * 100}%`, background: bikeColor(b) }} />
              </div>
              <span className="tabular-nums text-right font-medium">{n(b.speed, 1)}</span>
              <span className="tabular-nums text-right text-[#A1A1AA]">{n(b.speed_flat, 1)}<span className="text-[10px] text-[#52525B]"> ({b.flat_rides})</span></span>
              <span className="tabular-nums text-right text-[#A1A1AA]">{n(b.speed_hilly, 1)}<span className="text-[10px] text-[#52525B]"> ({b.hilly_rides})</span></span>
            </div>
          ))}
        </div>
        <p className="text-xs text-[#52525B] mt-3">km/h · (rides)</p>
      </Panel>
    </Block>
  );
}

export function GearTab() {
  const { data, isLoading } = useQuery({ queryKey: ["gear", "overview"], queryFn: gearApi.overview });
  const [adding, setAdding] = useState(false);
  if (isLoading || !data) return <Skeleton h={400} />;
  const active = data.bikes.filter((b) => !b.retired);
  const retired = data.bikes.filter((b) => b.retired);

  return (
    <div className="space-y-8">
      <Compare bikes={data.bikes} />

      <Block title="Bikes" action={!adding && <ActionButton onClick={() => setAdding(true)} icon={Plus}>Add a bike</ActionButton>}
             note={data.unassigned.rides ? `${data.unassigned.rides} rides have no bike (${data.unassigned.indoor} indoor) — pick one on the ride's page.` : undefined}>
        <div className="space-y-3">
          {adding && <BikeForm onDone={() => setAdding(false)} />}
          {active.map((b) => <BikeCard key={b.id} b={b} />)}
          {!data.bikes.length && !adding && <Empty>No bikes yet.</Empty>}
        </div>
      </Block>

      {retired.length > 0 && (
        <Block title="Retired">
          <div className="space-y-3">{retired.map((b) => <BikeCard key={b.id} b={b} />)}</div>
        </Block>
      )}
    </div>
  );
}
