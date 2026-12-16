"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bike as BikeIcon } from "lucide-react";
import { Pill } from "@/components/ui/kit";
import { bikeColor, gearApi } from "@/lib/gear-api";

/** Which bike this ride was on — auto from each bike's dates, or your pick (this ride / every ride of the trip). */
export function BikePicker({ activityId }: { activityId: string }) {
  const qc = useQueryClient();
  const router = useRouter();
  const { data } = useQuery({ queryKey: ["ride-bike", activityId], queryFn: () => gearApi.rideBike(activityId) });
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState<"ride" | "trip">("ride");
  const [msg, setMsg] = useState<string | null>(null);
  if (!data) return null;

  async function choose(body: { bike_id?: number | null; auto?: boolean }) {
    setMsg(null);
    try {
      const r = await gearApi.pick(activityId, { ...body, scope });
      if (scope === "trip") setMsg(`Set on ${r.activity_ids.length} rides of ${r.trip ?? "the trip"}`);
      setOpen(false);
      qc.invalidateQueries({ queryKey: ["ride-bike", activityId] });
      qc.invalidateQueries({ queryKey: ["gear"] });
      router.refresh();                     // estimated power uses the bike's weight
    } catch (e) {
      setMsg((e as Error).message);
    }
  }

  const b = data.bike;
  return (
    <div className="mt-3 rounded-2xl border border-[#27272A] bg-[#0D0D0F] px-4 py-3 text-sm">
      <div className="flex items-center gap-3">
        <BikeIcon size={15} className="shrink-0" style={{ color: b ? bikeColor(b) : "#52525B" }} />
        <span className="flex-1 min-w-0 truncate">
          {b ? <Link href="/omyra?tab=gear" className="hover:underline">{b.name}</Link> : <span className="text-[#71717A]">No bike of mine</span>}
          <span className="text-xs text-[#52525B]"> · {data.picked ? "your pick" : "from the bike's dates"}{b?.weight_kg ? ` · ${b.weight_kg} kg` : ""}</span>
        </span>
        <button onClick={() => setOpen(!open)} className="text-xs text-[#71717A] hover:text-[#FAFAFA] shrink-0">{open ? "Cancel" : "Change"}</button>
      </div>
      {open && (
        <div className="mt-3 space-y-2">
          <div className="flex flex-wrap gap-1.5">
            {data.bikes.filter((x) => !x.retired || x.id === b?.id).map((x) => (
              <Pill key={x.id} on={x.id === b?.id} onClick={() => choose({ bike_id: x.id })}>
                <span className="w-2 h-2 rounded-full" style={{ background: bikeColor(x) }} />{x.name}
              </Pill>
            ))}
            <Pill on={!b && data.picked} onClick={() => choose({ bike_id: null })}>Not mine</Pill>
            {data.picked && <Pill on={false} onClick={() => choose({ auto: true })}>Auto</Pill>}
          </div>
          <div className="flex items-center gap-2 text-xs text-[#71717A]">
            Apply to
            <Pill on={scope === "ride"} onClick={() => setScope("ride")}>This ride</Pill>
            <Pill on={scope === "trip"} onClick={() => setScope("trip")}>Every ride of this trip</Pill>
          </div>
        </div>
      )}
      {msg && <p className="text-xs text-[#A1A1AA] mt-2">{msg}</p>}
    </div>
  );
}
