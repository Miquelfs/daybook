"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, useRef } from "react";
import { type LifeWeekCell, type LifeGridResponse, type LifePeriod } from "@/lib/api";

// ── Grid geometry ─────────────────────────────────────────────────────────────
// One square per week, one row per year. Wide screens split the century into two halves
// side by side (0–49 | 50–99) so all of it fits one screen with bigger squares; narrow ones
// keep a single column. A small gap every 10 years, ages on the left, calendar years on the right.
const CELL_W  = 11;
const CELL_H  = 11;
const GAP     = 1;
const COLS    = 52;
const LABEL_W = 20;
const YEAR_W  = 26;
const HEADER_H = 18;
const DECADE_GAP = 4;
const BLOCK_GAP  = 14;
const SPLIT_FROM_PX = 860;      // container width where two halves start to beat one tall column

type Geo = { blockRows: number; halves: number; blockW: number; W: number; H: number };

function geometry(rows: number, halves: number): Geo {
  const blockRows = Math.ceil(rows / halves);
  const blockW = LABEL_W + COLS * (CELL_W + GAP) - GAP + YEAR_W;
  return {
    blockRows, halves, blockW,
    W: halves * blockW + (halves - 1) * BLOCK_GAP,
    H: HEADER_H + blockRows * (CELL_H + GAP) - GAP + Math.floor((blockRows - 1) / 10) * DECADE_GAP,
  };
}

// Reserved strips: relationship = top 10%, location = bottom 10%.
// Middle 80% split equally among all other categories.
const STRIP_H     = Math.round(CELL_H * 0.10);   // 1px at CELL_H=9
const CONTENT_H   = CELL_H - STRIP_H * 2;         // 7px middle
const LOCATION_CAT     = "location";
const RELATIONSHIP_CAT = "relationship";

// Gold is reserved for "today" — never use it for period fills.
const TODAY_COLOR  = "#F59E0B";
const PAST_COLOR   = "#27272A";
const FUTURE_COLOR = "#18181B";

// ── Colour resolution ─────────────────────────────────────────────────────────
const TAILWIND_HEX: Record<string, string> = {
  "slate-400":"#94a3b8","slate-500":"#64748b","slate-600":"#475569",
  "zinc-400":"#a1a1aa","zinc-500":"#71717a","zinc-600":"#52525b",
  "red-400":"#f87171","red-500":"#ef4444","red-600":"#dc2626",
  "orange-400":"#fb923c","orange-500":"#f97316",
  "amber-400":"#fbbf24","amber-500":"#f59e0b",
  "yellow-300":"#fde047","yellow-400":"#facc15",
  "lime-400":"#a3e635","lime-500":"#84cc16",
  "green-400":"#4ade80","green-500":"#22c55e","green-600":"#16a34a",
  "emerald-400":"#34d399","emerald-500":"#10b981","emerald-600":"#059669",
  "teal-400":"#2dd4bf","teal-500":"#14b8a6",
  "cyan-400":"#22d3ee","cyan-500":"#06b6d4",
  "sky-300":"#7dd3fc","sky-400":"#38bdf8","sky-500":"#0ea5e9","sky-600":"#0284c7",
  "blue-300":"#93c5fd","blue-400":"#60a5fa","blue-500":"#3b82f6","blue-600":"#2563eb",
  "indigo-400":"#818cf8","indigo-500":"#6366f1",
  "violet-400":"#a78bfa","violet-500":"#8b5cf6",
  "purple-400":"#c084fc","purple-500":"#a855f7",
  "fuchsia-400":"#e879f9","fuchsia-500":"#d946ef",
  "pink-400":"#f472b6","pink-500":"#ec4899",
  "rose-400":"#fb7185","rose-500":"#f43f5e","rose-600":"#e11d48",
};

export function colorHex(c: string | null | undefined): string {
  if (!c) return "#3f3f46";
  if (c.startsWith("#")) return c;
  return TAILWIND_HEX[c] ?? "#6b7280";
}

export const LIFE_PALETTE = TAILWIND_HEX;

function blockX(g: Geo, row: number) { return Math.floor(row / g.blockRows) * (g.blockW + BLOCK_GAP); }
function cellX(g: Geo, row: number, col: number) { return blockX(g, row) + LABEL_W + (col - 1) * (CELL_W + GAP); }
function cellY(g: Geo, row: number) {
  const r = row % g.blockRows;
  return HEADER_H + r * (CELL_H + GAP) + Math.floor(r / 10) * DECADE_GAP;
}

// ── Cell slice builder ────────────────────────────────────────────────────────
// Layout (top → bottom, CELL_H = 9px):
//   [0]   top 1px  → relationship strip (if active)
//   [1-7] mid 7px  → other categories split equally
//   [8]   bot 1px  → location strip (if active)
//
// Strip categories never expand into the middle even when alone.
function buildSlices(
  periods: LifePeriod[],
  x: number,
  y: number,
  visibleCategories: Set<string> | undefined,
): { fill: string; sy: number; sh: number }[] {
  const visible = !visibleCategories || visibleCategories.size === 0
    ? periods
    : periods.filter((p) => visibleCategories.has(p.category));

  const relPeriod  = visible.find((p) => p.category === RELATIONSHIP_CAT);
  const locPeriod  = visible.find((p) => p.category === LOCATION_CAT);
  const midPeriods = visible.filter(
    (p) => p.category !== LOCATION_CAT && p.category !== RELATIONSHIP_CAT
  );

  if (!relPeriod && !locPeriod && midPeriods.length === 0) return [];

  const slices: { fill: string; sy: number; sh: number }[] = [];

  // Top strip: relationship
  if (relPeriod) {
    slices.push({ fill: colorHex(relPeriod.color), sy: y, sh: STRIP_H });
  }

  // Middle: other categories
  if (midPeriods.length > 0) {
    const midTop = y + STRIP_H;
    const sliceH = CONTENT_H / midPeriods.length;
    midPeriods.forEach((p, i) => {
      slices.push({ fill: colorHex(p.color), sy: midTop + i * sliceH, sh: sliceH });
    });
  }

  // Bottom strip: location
  if (locPeriod) {
    slices.push({ fill: colorHex(locPeriod.color), sy: y + CELL_H - STRIP_H, sh: STRIP_H });
  }

  return slices;
}

// ── Late-year fill: cols 51–52 inherit from the nearest non-empty prior week ─
// Birthday-anchored years can have sparse final weeks when the period's end_date
// falls a few days before the cell's week_start. Walk back up to col 48 — past weeks only.
function fillWeek52(cells: LifeWeekCell[]): LifeWeekCell[] {
  const byKey = new Map(cells.map((c) => [`${c.row}:${c.col}`, c]));
  return cells.map((c) => {
    if (c.col < 51) return c;
    if (c.periods.length > 0) return c;
    if (!c.is_past) return c;            // never paint the future (or this week) with an ongoing period
    for (let col = c.col - 1; col >= 48; col--) {
      const prev = byKey.get(`${c.row}:${col}`);
      if (prev && prev.periods.length > 0) return { ...c, periods: prev.periods };
    }
    return c;
  });
}

// ── Types ─────────────────────────────────────────────────────────────────────

interface TooltipState {
  x: number;
  y: number;
  cell: LifeWeekCell;
}

export interface LifeGridProps {
  data: LifeGridResponse;
  visibleCategories?: Set<string>;
  eventsOnly?: boolean;
  /** period ids to bring forward — every other week dims */
  highlight?: Set<number> | null;
  /** the week tapped (row:col) — outlined */
  selected?: string | null;
  onSelect?: (cell: LifeWeekCell) => void;
  /** the year (row) tapped from its age / calendar-year gutter */
  selectedYear?: number | null;
  onSelectYear?: (age: number) => void;
}

// ── Main component ────────────────────────────────────────────────────────────

export function LifeGrid({ data, visibleCategories, eventsOnly, highlight, selected, onSelect,
                           selectedYear, onSelectYear }: LifeGridProps) {
  const router  = useRouter();
  const wrapRef = useRef<HTMLDivElement>(null);
  const [tooltip, setTooltip] = useState<TooltipState | null>(null);
  const [wide, setWide] = useState(false);

  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setWide(e.contentRect.width >= SPLIT_FROM_PX));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const cells = fillWeek52(data.cells);
  const rows  = cells.reduce((m, c) => Math.max(m, c.row + 1), 0);
  const g     = geometry(rows, wide ? 2 : 1);
  const birthYear = parseInt(data.birthdate.slice(0, 4), 10);
  const focus = highlight && highlight.size > 0 ? highlight : null;

  function showTip(e: React.PointerEvent, cell: LifeWeekCell) {
    if (e.pointerType !== "mouse") return;            // touch: the tap opens the week instead
    const rect = wrapRef.current?.getBoundingClientRect();
    if (!rect) return;
    setTooltip({ x: e.clientX - rect.left, y: e.clientY - rect.top, cell });
  }

  function handleCellClick(cell: LifeWeekCell) {
    if (onSelect) { setTooltip(null); onSelect(cell); return; }
    router.push(`/day/${cell.events[0]?.event_date ?? cell.week_start}`);
  }

  const labelRows = Array.from({ length: Math.ceil(rows / 10) }, (_, i) => i * 10);

  return (
    <div ref={wrapRef} className="relative w-full">
      <svg
        viewBox={`0 0 ${g.W} ${g.H}`}
        className="block mx-auto"
        style={{ width: "100%", height: "auto", maxHeight: wide ? "calc(100dvh - 200px)" : undefined, minHeight: wide ? 360 : undefined }}
        onMouseLeave={() => setTooltip(null)}
      >
        {/* Row gutters: tap an age or a year to open that year */}
        {onSelectYear && Array.from({ length: rows }, (_, r) => (
          <g key={`gut${r}`} className="cursor-pointer" onClick={() => { setTooltip(null); onSelectYear(r); }}>
            <title>{`Age ${r} · ${birthYear + r}–${birthYear + r + 1}`}</title>
            <rect x={blockX(g, r)} y={cellY(g, r) - GAP / 2} width={LABEL_W - 2} height={CELL_H + GAP}
              fill={selectedYear === r ? "#F59E0B" : "transparent"} opacity={selectedYear === r ? 0.2 : 1} rx={2} />
            <rect x={blockX(g, r) + g.blockW - YEAR_W + 1} y={cellY(g, r) - GAP / 2} width={YEAR_W - 1} height={CELL_H + GAP}
              fill={selectedYear === r ? "#F59E0B" : "transparent"} opacity={selectedYear === r ? 0.2 : 1} rx={2} />
            {selectedYear === r && r % 10 !== 0 && (
              <text x={blockX(g, r) + LABEL_W - 4} y={cellY(g, r) + CELL_H / 2 + 2.5}
                textAnchor="end" fontSize={7} fill="#F59E0B">{r}</text>
            )}
          </g>
        ))}

        {/* Ages (left) and calendar years (right) every 10 years */}
        {labelRows.map((d) => (
          <g key={d}>
            <text x={blockX(g, d) + LABEL_W - 4} y={cellY(g, d) + CELL_H / 2 + 2.5}
              textAnchor="end" fontSize={7} fill={selectedYear === d ? "#F59E0B" : "#71717A"} style={{ pointerEvents: "none" }}>{d}</text>
            <text x={blockX(g, d) + g.blockW - YEAR_W + 4} y={cellY(g, d) + CELL_H / 2 + 2.5}
              textAnchor="start" fontSize={6} fill="#52525B" style={{ pointerEvents: "none" }}>{birthYear + d}</text>
          </g>
        ))}

        {/* Week column headers, per half */}
        {Array.from({ length: g.halves }, (_, h) => h * g.blockRows).map((r0) =>
          [1, 13, 26, 39, 52].map((w) => (
            <text key={`${r0}:${w}`} x={cellX(g, r0, w) + CELL_W / 2} y={HEADER_H - 6}
              textAnchor="middle" fontSize={5.5} fill="#52525B">{w}</text>
          )))}

        {/* Cells */}
        {cells.map((cell) => {
          const x = cellX(g, cell.row, cell.col);
          const y = cellY(g, cell.row);
          const key = `${cell.row}:${cell.col}`;
          const hasEvents = cell.events.length > 0;
          const inFocus = !focus || cell.periods.some((p) => focus.has(p.id));
          const handlers = {
            onPointerEnter: (e: React.PointerEvent) => showTip(e, cell),
            onPointerLeave: () => setTooltip(null),
            onClick: () => handleCellClick(cell),
          };

          if (eventsOnly && !hasEvents) {
            return (
              <rect key={key} x={x} y={y} width={CELL_W} height={CELL_H}
                fill={cell.is_past ? PAST_COLOR : FUTURE_COLOR} opacity={0.3} rx={1}
                className="cursor-pointer" {...handlers} />
            );
          }

          const slices = buildSlices(cell.periods, x, y, visibleCategories);
          const hasMiddleSlice = slices.some((s) => s.sy > y && s.sy < y + CELL_H - STRIP_H);
          const hasFill = slices.length > 0;

          const baseColor = cell.is_current ? TODAY_COLOR
            : hasMiddleSlice ? "#09090B"
            : cell.is_past ? PAST_COLOR
            : FUTURE_COLOR;
          const opacity = !inFocus ? (cell.is_current ? 0.6 : 0.12)
            : !cell.is_past && !cell.is_current && !hasFill ? 0.55 : 1;

          return (
            <g key={key} opacity={opacity}>
              <rect x={x} y={y} width={CELL_W} height={CELL_H} fill={baseColor} rx={1}
                className="cursor-pointer hover:opacity-80 transition-opacity" {...handlers} />

              {!cell.is_current && slices.map((s, i) => (
                <rect key={i} x={x} y={s.sy} width={CELL_W} height={s.sh} fill={s.fill}
                  style={{ pointerEvents: "none" }} />
              ))}

              {hasEvents && (
                <circle cx={x + CELL_W / 2} cy={y + CELL_H / 2} r={2} fill="#FFFFFF"
                  style={{ pointerEvents: "none" }} />
              )}

              {selected === key && (
                <rect x={x - 1} y={y - 1} width={CELL_W + 2} height={CELL_H + 2} rx={2}
                  fill="none" stroke={TODAY_COLOR} strokeWidth={1.5} style={{ pointerEvents: "none" }} />
              )}
            </g>
          );
        })}
      </svg>

      {/* Tooltip (mouse only) */}
      {tooltip && (
        <div
          className="pointer-events-none absolute z-50 max-w-[230px] rounded-lg border border-[#27272A] bg-[#09090B] px-3 py-2 text-xs"
          style={{
            left: Math.max(0, Math.min(tooltip.x + 14, (wrapRef.current?.clientWidth ?? 240) - 240)),
            top: tooltip.y + 12,
          }}
        >
          <p className="font-medium text-[#FAFAFA]">
            Age {tooltip.cell.row}, week {tooltip.cell.col}
          </p>
          <p className="text-[#52525B] mb-1.5">
            {tooltip.cell.week_start} → {tooltip.cell.week_end}
          </p>
          {tooltip.cell.periods.length === 0 && (
            <p className="text-[#3F3F46] italic">No periods</p>
          )}
          {tooltip.cell.periods.map((p) => (
            <div key={p.id} className="flex items-center gap-1.5 mt-0.5">
              <span className="inline-block h-2 w-2 rounded-sm flex-shrink-0" style={{ background: colorHex(p.color) }} />
              <span className="text-[#A1A1AA] truncate">{p.label}</span>
              <span className="text-[#3F3F46] ml-auto flex-shrink-0">{p.category}</span>
            </div>
          ))}
          {tooltip.cell.events.map((ev) => (
            <div key={ev.id} className="flex items-center gap-1.5 mt-1 pt-1 border-t border-[#18181B]">
              <span className="text-white">·</span>
              <span className="text-white truncate">{ev.label}</span>
            </div>
          ))}
          {tooltip.cell.is_current && (
            <p className="mt-1.5 text-[#F59E0B] font-medium">← you are here</p>
          )}
        </div>
      )}
    </div>
  );
}

// ── Legend / filter ───────────────────────────────────────────────────────────

interface LegendProps {
  periods: LifePeriod[];
  visibleCategories: Set<string>;
  eventsOnly: boolean;
  onToggleCategory: (cat: string) => void;
  onToggleEventsOnly: () => void;
}

export function LifeLegend({
  periods, visibleCategories, eventsOnly,
  onToggleCategory, onToggleEventsOnly,
}: LegendProps) {
  const cats = Array.from(new Map(periods.map((p) => [p.category, p])).values());

  return (
    <div className="flex flex-wrap gap-2 mt-3">
      {cats.map((p) => {
        const active = visibleCategories.size === 0 || visibleCategories.has(p.category);
        return (
          <button
            key={p.category}
            onClick={() => onToggleCategory(p.category)}
            className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition-all ${
              active
                ? "border-[#27272A] text-[#A1A1AA]"
                : "border-[#18181B] text-[#3F3F46] opacity-40"
            }`}
          >
            <span className="inline-block h-2 w-2 rounded-sm flex-shrink-0"
              style={{ background: colorHex(p.color) }} />
            {p.category}
          </button>
        );
      })}

      <button
        onClick={onToggleEventsOnly}
        className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition-all ${
          eventsOnly
            ? "border-white/30 text-white bg-white/5"
            : "border-[#27272A] text-[#52525B] hover:text-[#A1A1AA]"
        }`}
      >
        <span className="inline-block h-2 w-2 rounded-full bg-white flex-shrink-0" />
        Events
      </button>
    </div>
  );
}
