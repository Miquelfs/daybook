"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Share2 } from "lucide-react";
import { ActionButton, Empty, Skeleton } from "@/components/ui/kit";
import { wrappedApi, type WrappedCard } from "@/lib/wrapped-api";

/** One card, on screen — the same layout the share PNG draws (app/api/wrapped/card). */
function Card({ c, title }: { c: WrappedCard; title: string }) {
  const cover = c.id === "cover";
  const stop = (e: React.MouseEvent) => e.stopPropagation();
  return (
    <div className="h-full flex flex-col px-7 pt-12 pb-7">
      <p className="text-xs uppercase tracking-[0.2em] text-[#71717A]">{c.eyebrow}</p>
      <div className={cover ? "mt-auto mb-auto" : "mt-6"}>
        <p className="font-semibold tracking-tight leading-none text-6xl break-words">{c.value}</p>
        {c.unit && <p className="text-lg text-[#A1A1AA] mt-2">{c.unit}</p>}
        {c.line && <p className="text-sm text-[#A1A1AA] mt-4 leading-relaxed">{c.line}</p>}
      </div>
      {c.items.length > 0 && (
        <div className="mt-8 divide-y divide-[#27272A] border-y border-[#27272A]">
          {c.items.map((it) => {
            const body = (
              <>
                <p className="text-[10px] uppercase tracking-widest text-[#52525B]">{it.label}</p>
                <p className="text-sm mt-0.5">{it.value}</p>
              </>
            );
            return it.href
              ? <Link key={it.label} href={it.href} onClick={stop} className="block py-2.5 hover:opacity-80">{body}</Link>
              : <div key={it.label} className="py-2.5">{body}</div>;
          })}
        </div>
      )}
      <div className="mt-auto pt-6 flex items-end justify-between gap-3">
        <div className="min-w-0">
          {c.sub && <p className="text-sm text-[#A1A1AA]">{c.sub}</p>}
          {c.href && (
            <Link href={c.href} onClick={stop} className="text-xs text-[#F59E0B] hover:underline">Open →</Link>
          )}
        </div>
        <p className="text-[10px] uppercase tracking-widest text-[#52525B] shrink-0">Daybook · {title}</p>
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
            <span className={`block h-0.5 rounded-full ${k <= i ? "bg-[#F59E0B]" : "bg-[#27272A]"}`} />
          </button>
        ))}
      </div>

      <div className="relative aspect-[9/16] max-h-[78vh] mx-auto rounded-2xl border border-[#27272A] bg-[#0D0D0F] overflow-hidden select-none cursor-pointer"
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
