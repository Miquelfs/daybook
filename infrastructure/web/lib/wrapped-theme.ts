// Wrapped cards are posters: each card its own solid colour (no gradients), white ink on it — the same
// on screen (components/wrapped/Story) and in the share PNG (app/api/wrapped/card). The app's
// amber-only rule doesn't apply here; DESIGN.md notes the exception.

export type CardTheme = { bg: string; fg: string; soft: string; line: string; disc: string };

const light = (bg: string): CardTheme => ({
  bg, fg: "#FFFFFF", soft: "rgba(255,255,255,0.74)", line: "rgba(255,255,255,0.22)", disc: "rgba(255,255,255,0.09)",
});

const THEMES: Record<string, CardTheme> = {
  cover: { bg: "#1C1917", fg: "#FAFAF9", soft: "#A8A29E", line: "rgba(250,250,249,0.16)", disc: "rgba(245,158,11,0.22)" },
  steps: light("#0F766E"),
  sport: light("#C2410C"),
  sleep: light("#1E3A8A"),
  mood: light("#6D28D9"),
  habits: light("#15803D"),
  people: light("#BE185D"),
  travel: light("#0369A1"),
  flying: light("#334155"),
  culture: light("#A16207"),
  milestones: light("#9A3412"),
  chess: light("#3F3F46"),
  bikes: light("#B91C1C"),
  best: { bg: "#F59E0B", fg: "#1C1917", soft: "rgba(28,25,23,0.72)", line: "rgba(28,25,23,0.18)", disc: "rgba(255,255,255,0.22)" },
  day_activity: light("#C2410C"),
  day_where: light("#0369A1"),
  day_felt: light("#6D28D9"),
  since: light("#0F766E"),
  since_far: light("#B45309"),
  since_climb: light("#7C2D12"),
};

export const cardTheme = (id: string): CardTheme => THEMES[id] ?? light("#3F3F46");

/** The big figure's size steps by length, so "42.2" is huge and "Sa Calobra loop" still fits. Index into a scale. */
export function sizeStep(value: string): number {
  const n = value.length;
  return n <= 4 ? 0 : n <= 7 ? 1 : n <= 10 ? 2 : n <= 16 ? 3 : n <= 26 ? 4 : 5;
}
