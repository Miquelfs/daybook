import { ImageResponse } from "next/og";
import { NextRequest } from "next/server";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { cardTheme, sizeStep } from "@/lib/wrapped-theme";

// One Wrapped card as a 1080 × 1920 PNG (a phone story) — the same poster as components/wrapped/Story:
// its own colour, white ink, the day's photo when there is one. Satori: every box is flex, no grid.
// Geist (OFL, assets/fonts) is read from disk — the Pi never fetches fonts or emoji.

const API = process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const PX = [300, 230, 180, 140, 108, 84];

type Card = { id: string; eyebrow: string; value: string; unit: string; line: string; sub: string | null;
  items: { label: string; value: string }[]; photo: string | null };

let fonts: Promise<{ name: string; data: Buffer; weight: 400 | 500 | 600; style: "normal" }[]> | null = null;
function loadFonts() {
  fonts ??= Promise.all(([["Regular", 400], ["Medium", 500], ["SemiBold", 600]] as const).map(async ([f, weight]) => ({
    name: "Geist", weight, style: "normal" as const,
    data: await readFile(join(process.cwd(), "assets/fonts", `Geist-${f}.ttf`)),
  })));
  return fonts;
}

async function photoData(path: string | null): Promise<string | null> {
  if (!path) return null;
  try {
    const r = await fetch(`${API}${path}`, { cache: "no-store" });
    const type = r.headers.get("content-type") ?? "";
    if (!r.ok || !type.startsWith("image/")) return null;
    return `data:${type};base64,${Buffer.from(await r.arrayBuffer()).toString("base64")}`;
  } catch {
    return null;
  }
}

const clamp = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

export async function GET(req: NextRequest) {
  const key = req.nextUrl.searchParams.get("key") ?? "";
  const i = Number(req.nextUrl.searchParams.get("i") ?? 0);
  const r = await fetch(`${API}/wrapped/${encodeURIComponent(key)}`, { cache: "no-store" });
  if (!r.ok) return new Response("No such Wrapped", { status: r.status });
  const w: { title: string; cards: Card[] } = await r.json();
  const c = w.cards[i];
  if (!c) return new Response("No such card", { status: 404 });
  const t = cardTheme(c.id);
  const [photo, fontData] = await Promise.all([photoData(c.photo), loadFonts()]);
  const items = c.items.slice(0, photo ? 2 : 4);
  const cover = c.id === "cover";

  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", position: "relative",
                    background: t.bg, color: t.fg, padding: "120px 90px 96px", fontFamily: "Geist" }}>
        <div style={{ position: "absolute", right: -260, top: -260, width: 820, height: 820, borderRadius: 410, background: t.disc }} />
        <div style={{ display: "flex", gap: 10 }}>
          {w.cards.map((x, k) => (
            <div key={x.id} style={{ flex: 1, height: 8, borderRadius: 4, background: k <= i ? t.fg : t.line }} />
          ))}
        </div>
        <div style={{ display: "flex", marginTop: 80, fontSize: 34, fontWeight: 500, letterSpacing: 7, color: t.soft, textTransform: "uppercase" }}>
          {c.eyebrow}
        </div>
        {photo ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={photo} alt="" width={900} height={520} style={{ marginTop: 44, width: 900, height: 520, objectFit: "cover", borderRadius: 36 }} />
        ) : null}
        <div style={{ display: "flex", flexDirection: "column", marginTop: cover && !photo ? "auto" : 56, marginBottom: cover && !photo ? "auto" : 0 }}>
          <div style={{ display: "flex", flexWrap: "wrap", fontSize: PX[sizeStep(c.value)], fontWeight: 600, lineHeight: 0.95, letterSpacing: -4 }}>
            {c.value}
          </div>
          {c.unit ? <div style={{ display: "flex", fontSize: 60, color: t.soft, marginTop: 22 }}>{c.unit}</div> : null}
          {c.line ? <div style={{ display: "flex", fontSize: 42, color: t.soft, marginTop: 34, lineHeight: 1.35 }}>{clamp(c.line, 110)}</div> : null}
        </div>
        {items.length ? (
          <div style={{ display: "flex", flexDirection: "column", marginTop: 70, borderTop: `2px solid ${t.line}` }}>
            {items.map((it) => (
              <div key={it.label} style={{ display: "flex", flexDirection: "column", padding: "24px 0", borderBottom: `2px solid ${t.line}` }}>
                <div style={{ display: "flex", fontSize: 26, fontWeight: 500, letterSpacing: 5, color: t.soft, textTransform: "uppercase" }}>{it.label}</div>
                <div style={{ display: "flex", fontSize: 42, fontWeight: 500, marginTop: 8 }}>{clamp(it.value, 60)}</div>
              </div>
            ))}
          </div>
        ) : null}
        <div style={{ display: "flex", flexDirection: "column", marginTop: "auto" }}>
          {c.sub ? <div style={{ display: "flex", fontSize: 40, color: t.soft, marginBottom: 36 }}>{clamp(c.sub, 90)}</div> : null}
          <div style={{ display: "flex", fontSize: 28, fontWeight: 500, letterSpacing: 6, color: t.soft, textTransform: "uppercase" }}>
            {clamp(`Daybook · ${w.title}`, 48)}
          </div>
        </div>
      </div>
    ),
    { width: 1080, height: 1920, fonts: fontData, headers: { "Cache-Control": "no-store" } },
  );
}
