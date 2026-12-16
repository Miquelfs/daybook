"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { format, parseISO } from "date-fns";
import { Car, Bike, Plus, Wrench } from "lucide-react";
import { fmtAmount } from "@/lib/money-api";
import { vehiclesApi, KIND_LABEL, vehicleColor, type InboxLeg, type VehicleOverview } from "@/lib/statements-api";
import { ActionButton, Block, Empty, PageHeader, Panel, Skeleton, Stat } from "@/components/ui/kit";
import { ExploreTabs } from "@/components/explore/ExploreTabs";
import { VehicleForm } from "@/components/vehicles/VehicleForm";
import { AreaPlan } from "@/components/plan/AreaPlan";

const km = (n: number | null | undefined) => (n == null ? "—" : Math.round(n).toLocaleString("en-GB"));
const time = (iso: string) => format(parseISO(iso), "HH:mm");

function Due({ o }: { o: VehicleOverview }) {
  const r = o.next_reminder;
  if (!r || !r.date) return <p className="text-xs text-[#52525B]">Nothing due</p>;
  const days = r.days_left ?? 0;
  const when = days < 0 ? `${-days}d overdue` : days === 0 ? "today" : days <= 60 ? `in ${days}d` : format(parseISO(r.date), "MMM yyyy");
  const kmPart = r.by === "km" && r.km_left != null ? ` · ${km(Math.max(0, r.km_left))} km to go` : "";
  const tone = days < 0 ? "bg-rose-500/10 text-rose-400" : days <= 30 ? "bg-[#F59E0B]/10 text-[#F59E0B]" : "bg-[#18181B] text-[#A1A1AA]";
  return (
    <span className={`inline-flex items-center gap-1.5 text-xs px-2 py-0.5 rounded-full max-w-full ${tone}`}>
      <Wrench size={11} className="shrink-0" /><span className="truncate">{r.title} · {when}{kmPart}</span>
    </span>
  );
}

function VehicleCard({ o }: { o: VehicleOverview }) {
  const v = o.vehicle;
  const Icon = v.kind === "car" ? Car : Bike;
  const c = vehicleColor(v.kind);
  return (
    <Link href={`/explore/vehicles/${v.id}`}
          className={`block rounded-2xl border border-[#27272A] bg-[#0D0D0F] overflow-hidden hover:border-[#3F3F46] transition-colors ${v.sold_on ? "opacity-70" : ""}`}>
      <div className="h-1.5" style={{ background: c }} />
      <div className="p-4 space-y-4">
        <div className="flex items-center gap-2.5">
          <span className="w-9 h-9 rounded-xl flex items-center justify-center shrink-0"
                style={{ background: `color-mix(in srgb, ${c} 16%, transparent)`, color: c }}>
            <Icon size={18} />
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-base font-medium truncate">{v.name}</p>
            <p className="text-xs text-[#71717A] truncate">
              {[v.make_model, v.plate].filter(Boolean).join(" · ") || KIND_LABEL[v.kind]}{v.sold_on && " · sold"}
            </p>
          </div>
        </div>
        <div className="flex items-baseline justify-between gap-3">
          <div>
            <p className="text-[10px] uppercase tracking-widest text-[#52525B]">Odometer</p>
            <p className="text-lg font-semibold tabular-nums">{km(o.odometer)} <span className="text-xs font-normal text-[#71717A]">km</span></p>
            <p className="text-[11px] text-[#71717A]">{o.reading_age_days != null ? `read ${o.reading_age_days}d ago` : "no reading yet"}</p>
          </div>
          <div className="text-right">
            <p className="text-[10px] uppercase tracking-widest text-[#52525B]">€ / km</p>
            <p className="text-lg font-semibold tabular-nums">{o.per_km_period != null ? `€${o.per_km_period.toFixed(2)}` : "—"}</p>
            <p className="text-[11px] text-[#71717A]">last 12 months</p>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-2">
          <Stat label="Km · 12 mo" value={km(o.km_period || o.gps.km_period)}
                sub={`${o.days_used_period} day${o.days_used_period === 1 ? "" : "s"} used`} />
          <Stat label="Cost · 12 mo" value={fmtAmount(o.cost_period)} sub={`${fmtAmount(o.per_month)} a month`} />
        </div>
        <Due o={o} />
      </div>
    </Link>
  );
}

// A drive the GPS saw that no tag settles — no Scooter ride / Car drive tag that day, or both.
function InboxRow({ leg, vehicles, onDone }: { leg: InboxLeg; vehicles: VehicleOverview[]; onDone: () => void }) {
  const pick = useMutation({
    mutationFn: (vid: number) => vehiclesApi.pickLeg(leg.date, leg.start, vid),
    onSuccess: onDone,
  });
  const place = leg.start_place && leg.end_place && leg.start_place !== leg.end_place
    ? `${leg.start_place} → ${leg.end_place}` : leg.start_place ?? "—";
  return (
    <div className="px-4 py-2.5">
      <div className="flex items-center gap-3">
        <Link href={`/day/${leg.date}`} className="text-xs text-[#71717A] hover:text-[#FAFAFA] w-24 shrink-0 tabular-nums">
          {format(parseISO(leg.date), "EEE d MMM")} {time(leg.start)}
        </Link>
        <p className="text-sm flex-1 min-w-0 truncate">{place}</p>
        <span className="text-sm tabular-nums shrink-0">{leg.km.toFixed(1)} km</span>
      </div>
      <div className="flex flex-wrap gap-1.5 mt-2 pl-[6.75rem]">
        {vehicles.map(({ vehicle: v }) => (
          <button key={v.id} disabled={pick.isPending} onClick={() => pick.mutate(v.id)}
                  className="text-xs px-2.5 py-1 rounded-full border border-[#27272A] text-[#A1A1AA] hover:border-[#F59E0B] hover:text-[#F59E0B] disabled:opacity-50">
            {v.name}
          </button>
        ))}
        <button disabled={pick.isPending} onClick={() => pick.mutate(0)}
                className="text-xs px-2.5 py-1 rounded-full border border-[#27272A] text-[#52525B] hover:text-[#A1A1AA] disabled:opacity-50">
          Not mine
        </button>
      </div>
    </div>
  );
}

export default function VehiclesPage() {
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const { data, isLoading } = useQuery({ queryKey: ["vehicles"], queryFn: () => vehiclesApi.list() });
  const { data: inbox = [] } = useQuery({ queryKey: ["vehicles", "inbox"], queryFn: () => vehiclesApi.inbox() });
  const create = useMutation({
    mutationFn: vehiclesApi.create,
    onSuccess: () => { setAdding(false); qc.invalidateQueries({ queryKey: ["vehicles"] }); },
  });
  const active = (data ?? []).filter((o) => !o.vehicle.sold_on);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["vehicles"] }); qc.invalidateQueries({ queryKey: ["area-plan", "vehicles"] }); };

  return (
    <main className="max-w-3xl mx-auto px-4 pb-24 pt-8 space-y-8">
      <PageHeader title="Vehicles" subtitle="The car and the scooter — kilometres, routes, what they cost and what's due"
                  tabs={<ExploreTabs active="/explore/vehicles" />} />
      <Block title="Your vehicles" note="Kilometres from the odometer, routes from the GPS, costs from your Transportation expenses in Money."
             action={!adding && <ActionButton icon={Plus} onClick={() => setAdding(true)}>Add</ActionButton>}>
        {adding && (
          <Panel className="p-4 mb-3">
            <VehicleForm onSave={(v) => create.mutate(v)} saving={create.isPending}
                         error={create.error ? (create.error as Error).message : null} />
          </Panel>
        )}
        {isLoading ? <Skeleton h={120} /> : !data?.length ? (
          !adding && <Empty>No vehicles yet — add the car and the scooter.</Empty>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {data.map((o) => <VehicleCard key={o.vehicle.id} o={o} />)}
          </div>
        )}
      </Block>

      {inbox.length > 0 && active.length > 0 && (
        <Block title={`Who drove this? · ${inbox.length}`}
               note="Drives the GPS saw on days with no Scooter ride / Car drive tag (last 30 days), or with both. Picking a vehicle on an untagged day tags the day too.">
          <Panel className="divide-y divide-[#18181B]">
            {inbox.map((l) => <InboxRow key={`${l.date}-${l.start}`} leg={l} vehicles={active} onDone={refresh} />)}
          </Panel>
        </Block>
      )}

      <AreaPlan area="vehicles" />
    </main>
  );
}
