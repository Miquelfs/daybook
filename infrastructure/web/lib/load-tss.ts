/** The TSS an activity adds to fitness / fatigue — what the load model counts (compute_training_load):
 *  Garmin's power TSS, else Daybook's heart-rate TSS, else an estimate from duration and average HR. */
export type LoadTss = { load_tss?: number | null; load_source?: "power" | "hr" | "estimate" | null };

const SOURCE: Record<string, string> = {
  power: "from power (Garmin)", hr: "from heart rate", estimate: "estimated from duration and average HR",
};

export function loadTssLabel(r: LoadTss & { training_stress_score?: number | null }): string | null {
  const v = r.load_tss ?? r.training_stress_score;
  if (!v) return null;
  return `${r.load_source === "estimate" ? "~" : ""}${Math.round(v)} TSS`;
}

export function loadTssTitle(r: LoadTss): string | undefined {
  return r.load_source ? `Counts toward fitness & fatigue — ${SOURCE[r.load_source]}` : undefined;
}
