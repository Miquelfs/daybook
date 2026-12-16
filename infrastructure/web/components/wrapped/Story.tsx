"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Share2 } from "lucide-react";
import { ActionButton, Empty, Skeleton } from "@/components/ui/kit";
import { photoSrc, wrappedApi, type WrappedCard } from "@/lib/wrapped-api";
import { cardTheme, sizeStep } from "@/lib/wrapped-theme";

const SIZES = ["text-8xl", "text-7xl", "text-6xl", "text-5xl", "text-4xl", "text-3xl"];

/** One card, on screen — a poster in its own colour; the share PNG (app/api/wrapped/card) draws the same. */
function Card({ c, title }: { c: WrappedCard; title: string }) {
  const t = cardTheme(c.id);
  const cover = c.id === "cover";
  const stop = (e: React.MouseEvent) => e.stopPropagation();
  const items = c.items.slice(0, c.photo ? 2 : 4);
  return (
    <div className="relative h-full flex flex-col px-6 pt-10 pb-6 overflow-hidden" style={{ background: t.bg, color: t.fg }}>
      <div className="absolute -right-24 -top-24 w-72 h-72 rounded-full pointer-events-none" style={{ background: t.disc }} />
      <p className="relative text-[11px] uppercase tracking-[0.22em] font-medium" style={{ color: t.soft }}>{c.eyebrow}</p>
      {c.photo && (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={photoSrc(c.photo)} alt="" className="relative mt-4 w-full h-40 object-cover rounded-xl" />
      )}
      <div className={`relative ${cover && !c.photo ? "my-auto" : "mt-5"}`}>
        <p className={`font-semibold tracking-tight leading-[0.95] break-words ${SIZES[sizeStep(c.value)]}`}>{c.value}</p>
        {c.unit && <p className="text-xl mt-2" style={{ color: t.soft }}>{c.unit}</p>}
        {c.line && <p className="text-sm mt-3 leading-relaxed line-clamp-3" style={{ color: t.soft }}>{c.line}</p>}
      </div>
      {items.length > 0 && (
        <div className="relative mt-6" style={{ borderTop: `1px solid ${t.line}` }}>
          {items.map((it) => {
            const body = (
              <>
                <p className="text-[10px] uppercase tracking-widest" style={{ color: t.soft }}>{it.label}</p>
                <p className="text-sm font-medium mt-0.5 line-clamp-2">{it.value}</p>
              </>
            );
            const cls = "block py-2";
            const style = { borderBottom: `1px solid ${t.line}` };
            return it.href
              ? <Link key={it.label} href={it.href} onClick={stop} className={`${cls} hover:opacity-80`} style={style}>{body}</Link>
              : <div key={it.label} className={cls} style={style}>{body}</div>;
          })}
        </div>
      )}
      <div className="relative mt-auto pt-4 flex items-end justify-between gap-3">
        <div className="min-w-0">
          {c.sub && <p className="text-sm line-clamp-2" style={{ color: t.soft }}>{c.sub}</p>}
          {c.href && <Link href={c.href} onClick={stop} className="text-xs font-medium underline underline-offset-2">Open →</Link>}
        </div>
        <p className="text-[9px] uppercase tracking-[0.2em] shrink-0 max-w-[45%] truncate" style={{ color: t.soft }}>Daybook · {title}</p>
      </div>
    </div>
  );
}

/** Instagram-style: tap the right of the card (or →) for the next one, the left (or ←) to go back. */
export function Story({ wkey }: { wkey: string }) {
  const { data: w, isLoading, isError } = useQuery({ queryKey: ["wrapped", wkey], queryFn: () => wrappedApi.one(wkey) });
  const [i, setI] = useState(0);
  const [sharing, setSharing] = useState(false);
  const n = w?.cards.length ?? 0;
  const go = useCallback((d: number) => setI((x) => Math.max(0, Math.min(n - 1, x + d))), [n]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight" || e.key === " ") go(1);
      if (e.key === "ArrowLeft") go(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go]);

  async function share() {
    if (!w) return;
    setSharing(true);
    try {
      const blob = await fetch(wrappedApi.cardUrl(wkey, i)).then((r) => r.blob());
      const file = new File([blob], `daybook-${wkey.replace(":", "-")}-${i + 1}.png`, { type: "image/png" });
      if (navigator.canShare?.({ files: [file] })) {
        await navigator.share({ files: [file], title: w.title });
      } else {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(file);
        a.download = file.name;
        a.click();
        URL.revokeObjectURL(a.href);
      }
    } catch {
      /* share sheet dismissed */
    } finally {
      setSharing(false);
    }
  }

  if (isLoading) return <Skeleton h={640} className="max-w-sm mx-auto" />;
  if (isError || !w) return <Empty>This Wrapped doesn&apos;t exist (yet).</Empty>;
  const c = w.cards[i];

  return (
    <div className="max-w-sm mx-auto">
      <div className="flex gap-1 mb-3" aria-hidden>
        {w.cards.map((x, k) => (
          <button key={x.id} onClick={() => setI(k)} className="flex-1 py-1">
            <span className="block h-1 rounded-full" style={{ background: k <= i ? cardTheme(x.id).bg : "var(--viz-grid)" }} />
          </button>
        ))}
      </div>

      <div className="relative mx-auto rounded-3xl overflow-hidden select-none cursor-pointer"
           style={{ height: "min(78vh, 680px)", aspectRatio: "9 / 16" }}
           onClick={(e) => {
             const r = e.currentTarget.getBoundingClientRect();
             go(e.clientX - r.left < r.width * 0.3 ? -1 : 1);
           }}>
        <Card c={c} title={w.title} />
      </div>

      <div className="flex items-center justify-between mt-4">
        <div className="flex items-center gap-1">
          <button onClick={() => go(-1)} disabled={i === 0} className="p-1.5 text-[#71717A] hover:text-[#FAFAFA] disabled:opacity-30" title="Back">
            <ChevronLeft size={16} />
          </button>
          <span className="text-xs text-[#71717A] tabular-nums">{i + 1} / {n}</span>
          <button onClick={() => go(1)} disabled={i === n - 1} className="p-1.5 text-[#71717A] hover:text-[#FAFAFA] disabled:opacity-30" title="Next">
            <ChevronRight size={16} />
          </button>
        </div>
        <ActionButton onClick={share} icon={Share2}>{sharing ? "Making the image…" : "Share this card"}</ActionButton>
      </div>
    </div>
  );
}
