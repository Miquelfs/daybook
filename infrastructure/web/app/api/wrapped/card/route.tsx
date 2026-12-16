import { ImageResponse } from "next/og";
import { NextRequest } from "next/server";

// One Wrapped card as a 1080 × 1920 PNG (a phone story) — the same layout as components/wrapped/Story.
// Paper colours, neutral ink, amber only for the progress marks. Satori: every box is flex, no grid.

const API = process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const PAPER = "#F3EFE6";
const INK = "#1C1917";
const SOFT = "#57534E";
const FAINT = "#A8A29E";
const LINE = "#DCD3BF";
const AMBER = "#D97706";

type Card = { id: string; eyebrow: string; value: string; unit: string; line: string; sub: string | null;
  items: { label: string; value: string }[] };

export async function GET(req: NextRequest) {
  const key = req.nextUrl.searchParams.get("key") ?? "";
  const i = Number(req.nextUrl.searchParams.get("i") ?? 0);
  const r = await fetch(`${API}/wrapped/${encodeURIComponent(key)}`, { cache: "no-store" });
  if (!r.ok) return new Response("No such Wrapped", { status: r.status });
  const w: { title: string; cards: Card[] } = await r.json();
  const c = w.cards[i];
  if (!c) return new Response("No such card", { status: 404 });
  const cover = c.id === "cover";
  const big = c.value.length > 12 ? 150 : c.value.length > 7 ? 200 : 260;

  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", background: PAPER,
                    color: INK, padding: "110px 90px 90px" }}>
        <div style={{ display: "flex", gap: 10 }}>
          {w.cards.map((x, k) => (
            <div key={x.id} style={{ flex: 1, height: 6, borderRadius: 3, background: k <= i ? AMBER : LINE }} />
          ))}
        </div>
        <div style={{ display: "flex", marginTop: 90, fontSize: 34, letterSpacing: 8, color: SOFT, textTransform: "uppercase" }}>
          {c.eyebrow}
        </div>
        <div style={{ display: "flex", flexDirection: "column", marginTop: cover ? "auto" : 50, marginBottom: cover ? "auto" : 0 }}>
          <div style={{ display: "flex", fontSize: big, lineHeight: 1, letterSpacing: -6 }}>{c.value}</div>
          {c.unit ? <div style={{ display: "flex", fontSize: 52, color: SOFT, marginTop: 24 }}>{c.unit}</div> : null}
          {c.line ? <div style={{ display: "flex", fontSize: 40, color: SOFT, marginTop: 40, lineHeight: 1.4 }}>{c.line}</div> : null}
        </div>
        {c.items.length ? (
          <div style={{ display: "flex", flexDirection: "column", marginTop: 80, borderTop: `2px solid ${LINE}` }}>
            {c.items.slice(0, 6).map((it) => (
              <div key={it.label} style={{ display: "flex", flexDirection: "column", padding: "26px 0", borderBottom: `2px solid ${LINE}` }}>
                <div style={{ display: "flex", fontSize: 26, letterSpacing: 5, color: FAINT, textTransform: "uppercase" }}>{it.label}</div>
                <div style={{ display: "flex", fontSize: 40, marginTop: 8 }}>{it.value}</div>
              </div>
            ))}
          </div>
        ) : null}
        <div style={{ display: "flex", flexDirection: "column", marginTop: "auto" }}>
          {c.sub ? <div style={{ display: "flex", fontSize: 38, color: SOFT, marginBottom: 40 }}>{c.sub}</div> : null}
          <div style={{ display: "flex", fontSize: 28, letterSpacing: 6, color: FAINT, textTransform: "uppercase" }}>
            Daybook · {w.title}
          </div>
        </div>
      </div>
    ),
    { width: 1080, height: 1920, headers: { "Cache-Control": "no-store" } },
  );
}
