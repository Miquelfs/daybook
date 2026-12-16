"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { wrappedApi } from "@/lib/wrapped-api";

/** Today, only when one is new (a year from 20 Dec, a birthday year, a year since a life event): one quiet line. */
export function WrappedPrompt() {
  const { data } = useQuery({ queryKey: ["wrapped-list"], queryFn: wrappedApi.list, staleTime: 60 * 60_000 });
  const f = data?.fresh;
  if (!f) return null;
  return (
    <Link href={`/wrapped/${encodeURIComponent(f.key)}`}
          className="flex items-center gap-3 bg-[#0D0D0F] border border-[#27272A] rounded-2xl px-4 py-3 hover:border-[#F59E0B]/40 transition-colors">
      <Sparkles size={14} className="text-[#F59E0B] shrink-0" />
      <span className="text-sm flex-1 min-w-0 truncate">{f.title} — your Wrapped is ready</span>
      <span className="text-xs text-[#F59E0B] shrink-0">Play →</span>
    </Link>
  );
}
