"use client";

import { useState } from "react";
import { AlertTriangle } from "lucide-react";

export const BOOST_TYPE = "Cycling - Z2 + VO2 (trainer)";

export type SessionWarning = { kind: "window" | "intensity" | "vo2"; text: string };

/** What to check before riding a session where it sits (GET /goals/{id}/week → warnings). */
export function SessionWarnings({ warnings, compact = false }: { warnings?: SessionWarning[] | null; compact?: boolean }) {
  if (!warnings?.length) return null;
  return (
    <div className={compact ? "mt-1 space-y-0.5" : "space-y-1.5"}>
      {warnings.map((w, i) => (
        <p key={i} className={`flex items-start gap-1.5 text-[#F59E0B] ${compact ? "text-[10px]" : "text-xs"}`}>
          <AlertTriangle size={compact ? 10 : 12} className="shrink-0 mt-[2px]" />
          <span>{w.text}</span>
        </p>
      ))}
    </div>
  );
}

const OPTIONS = [
  { key: "auto", label: "Plan decides", hint: "the set goes on when the week has room for it" },
  { key: "on", label: "With VO2", hint: "harder: the VO2 set, whatever's around it" },
  { key: "off", label: "All Z2", hint: "softer: the whole ride steady Z2" },
] as const;

/** The Z2 + VO2 ride's two versions: let the plan decide, or pick the harder / softer one yourself. */
export function Vo2Choice({ sessionId, choice, on, onChange, compact = false }: {
  sessionId: number; choice: string | null | undefined; on: boolean; onChange: () => void; compact?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const value = choice ?? "auto";

  async function pick(v: string) {
    if (v === value || busy) return;
    setBusy(true);
    try {
      await fetch(`/api/race-plans/sessions/${sessionId}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ vo2_choice: v }),
      });
      onChange();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={compact ? "mt-1.5" : ""}>
      {!compact && (
        <p className="text-[10px] text-[#52525B] uppercase tracking-wider mb-1.5">
          Version · now {on ? "with the VO2 set" : "all Z2"}
        </p>
      )}
      <div className="inline-flex rounded-lg border border-[#27272A] p-0.5 bg-[#09090B]">
        {OPTIONS.map((o) => (
          <button key={o.key} onClick={() => pick(o.key)} disabled={busy} title={o.hint}
                  className={`px-2.5 py-1 rounded-md transition-colors disabled:opacity-50 ${compact ? "text-[10px]" : "text-xs"} ${
                    value === o.key ? "bg-[#27272A] text-[#FAFAFA]" : "text-[#71717A] hover:text-[#A1A1AA]"}`}>
            {o.label}
          </button>
        ))}
      </div>
      {!compact && <p className="text-[11px] text-[#52525B] mt-1.5">{OPTIONS.find((o) => o.key === value)?.hint}</p>}
    </div>
  );
}
