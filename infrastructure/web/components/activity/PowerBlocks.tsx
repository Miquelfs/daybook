import type { PowerBlock } from "@/lib/api";

// Power zones on the same intensity ramp as the HR card
export const POWER_ZONE_COLOR: Record<string, string> = {
  Z1: "var(--viz-i1)", Z2: "var(--viz-i3)", Z3: "var(--viz-i4)", Z4: "var(--viz-i5)",
  Z5: "var(--viz-i6)", Z6: "var(--viz-i7)", Z7: "var(--viz-i7)",
};

export function mmss(s: number) {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = Math.round(s % 60);
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${m}:${String(x).padStart(2, "0")}`;
}

/** A trainer ride as its steady blocks: width = time, height = power, colour = zone. */
export function PowerBlocks({ blocks }: { blocks: PowerBlock[] }) {
  const total = blocks.reduce((s, b) => s + b.secs, 0);
  const top = Math.max(...blocks.map((b) => b.avg_w), 1);
  return (
    <section className="mb-8">
      <div className="flex items-center justify-between mb-3">
        <p className="text-xs text-[#52525B] uppercase tracking-widest">Blocks</p>
        <span className="text-[10px] text-[#71717A]">read from the power — {blocks.length} steady stretches</span>
      </div>
      <div className="bg-[#0D0D0F] border border-[#27272A] rounded-2xl p-4">
        <div className="flex items-end gap-px h-36">
          {blocks.map((b, i) => {
            const w = (b.secs / total) * 100;
            const wide = w >= 9;
            return (
              <div key={i} className="h-full flex flex-col justify-end min-w-0" style={{ width: `${w}%` }}
                   title={`${mmss(b.secs)} · ${b.avg_w} W${b.zone ? ` · ${b.zone}` : ""}${b.avg_hr ? ` · ${b.avg_hr} bpm` : ""}`}>
                {wide && (
                  <div className="text-center leading-tight mb-1 tabular-nums">
                    <p className="text-[11px] text-[#FAFAFA] font-medium">{b.avg_w} W</p>
                    <p className="text-[10px] text-[#71717A]">{mmss(b.secs)}{b.zone ? ` · ${b.zone}` : ""}</p>
                  </div>
                )}
                <div className="rounded-t-sm" style={{
                  height: `${Math.max(6, (b.avg_w / top) * (wide ? 62 : 80))}%`,
                  background: b.zone ? POWER_ZONE_COLOR[b.zone] : "var(--viz-ref)",
                }} />
              </div>
            );
          })}
        </div>
        <div className="mt-4 border-t border-[#18181B] pt-2 overflow-x-auto">
          <table className="w-full text-xs tabular-nums">
            <thead>
              <tr className="text-[10px] text-[#52525B] uppercase tracking-widest text-right">
                <th className="text-left font-normal py-1">From</th><th className="font-normal">Time</th>
                <th className="font-normal">Power</th><th className="font-normal">% FTP</th>
                <th className="font-normal">HR</th><th className="font-normal">Max</th><th className="font-normal">rpm</th>
              </tr>
            </thead>
            <tbody>
              {blocks.map((b, i) => (
                <tr key={i} className="text-right text-[#A1A1AA] border-t border-[#18181B]">
                  <td className="text-left py-1.5">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full" style={{ background: b.zone ? POWER_ZONE_COLOR[b.zone] : "var(--viz-ref)" }} />
                      {mmss(b.start_s)}
                    </span>
                  </td>
                  <td>{mmss(b.secs)}</td>
                  <td className="text-[#FAFAFA]">{b.avg_w} W</td>
                  <td>{b.pct_ftp != null ? `${b.pct_ftp}%` : "—"}{b.zone ? <span className="text-[#52525B]"> {b.zone}</span> : null}</td>
                  <td>{b.avg_hr ?? "—"}</td>
                  <td>{b.max_hr ?? "—"}</td>
                  <td>{b.avg_cad ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
