"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { format, parseISO } from "date-fns";
import { Block, Empty, Hero, PageHeader, Panel, Skeleton } from "@/components/ui/kit";
import { wrappedApi, type Occasion, type WrappedKind } from "@/lib/wrapped-api";

const GROUPS: { title: string; kinds: WrappedKind[]; note?: string }[] = [
  { title: "Years", kinds: ["year"] },
  { title: "Birthday to birthday", kinds: ["birthday"] },
  { title: "A year since…", kinds: ["event"], note: "The year after each life event, once it has passed." },
  { title: "Decades", kinds: ["age", "decade"] },
];

const span = (o: Occasion) =>
  `${format(parseISO(o.start), "d MMM yyyy")} – ${o.so_far ? "now" : format(parseISO(o.end), "d MMM yyyy")}`;

export default function WrappedPage() {
  const { data, isLoading } = useQuery({ queryKey: ["wrapped-list"], queryFn: wrappedApi.list });
  const lead = data?.fresh ?? data?.occasions.find((o) => o.kind === "year");

  return (
    <main className="max-w-2xl mx-auto px-4 pb-20 pt-8">
      <PageHeader back={{ href: "/life", label: "Life" }} title="Wrapped"
                  subtitle="Your data as story cards — for a year, a birthday, a decade, a year after" />
      {isLoading ? <Skeleton h={300} /> : !data?.occasions.length ? (
        <Empty>Not enough days in Daybook yet — a Wrapped needs at least a month.</Empty>
      ) : (
        <div className="space-y-8">
          {lead && (
            <Link href={`/wrapped/${encodeURIComponent(lead.key)}`} className="block hover:opacity-90">
              <Hero eyebrow={data.fresh ? "Ready for you" : lead.sub} value={lead.title} sub={`${span(lead)} · tap to play`} />
            </Link>
          )}
          {GROUPS.map((g) => {
            const list = data.occasions.filter((o) => g.kinds.includes(o.kind) && o.key !== lead?.key);
            if (!list.length) return null;
            return (
              <Block key={g.title} title={g.title} note={g.note}>
                <Panel>
                  <div className="divide-y divide-[#18181B]">
                    {list.map((o) => (
                      <Link key={o.key} href={`/wrapped/${encodeURIComponent(o.key)}`}
                            className="px-4 py-2.5 flex items-baseline justify-between gap-3 hover:bg-[#18181B]/50">
                        <span className="text-sm font-medium truncate">{o.title}</span>
                        <span className="text-xs text-[#71717A] shrink-0 tabular-nums">
                          {o.fresh && <span className="text-[#F59E0B]">new · </span>}{span(o)}
                        </span>
                      </Link>
                    ))}
                  </div>
                </Panel>
              </Block>
            );
          })}
        </div>
      )}
    </main>
  );
}
