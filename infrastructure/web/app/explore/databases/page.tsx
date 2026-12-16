import Link from "next/link";
import { BookOpen, Music, Plane, Tv, Utensils, type LucideIcon } from "lucide-react";
import { ExploreTabs } from "@/components/explore/ExploreTabs";
import { PageHeader } from "@/components/ui/kit";
import { api } from "@/lib/api";
import { booksApi } from "@/lib/books-api";
import { passengerFlightsApi } from "@/lib/passenger-flights-api";
import { songsApi } from "@/lib/songs-api";
import { showsApi } from "@/lib/shows-api";

export const dynamic = "force-dynamic";

const n = (v: number | null | undefined) => (v == null ? "—" : Math.round(v).toLocaleString("en-GB"));

/** Count per year as small bars — the last 8 years, this year in the database's colour. */
function YearBars({ byYear, color }: { byYear: Record<string, number>; color: string }) {
  const now = new Date().getFullYear();
  const years = Array.from({ length: 8 }, (_, i) => String(now - 7 + i));
  const max = Math.max(1, ...years.map((y) => byYear[y] ?? 0));
  return (
    <div className="flex items-end gap-1 h-10" aria-hidden>
      {years.map((y) => {
        const v = byYear[y] ?? 0;
        return (
          <div key={y} className="flex-1 flex flex-col items-center gap-1" title={`${y}: ${v}`}>
            <div className="w-full rounded-sm" style={{
              height: `${Math.max(v ? 8 : 2, (v / max) * 100)}%`,
              background: y === String(now) ? color : `color-mix(in srgb, ${color} 35%, transparent)`,
            }} />
          </div>
        );
      })}
    </div>
  );
}

function DbCard({ href, icon: Icon, color, title, value, unit, line, top, byYear }: {
  href: string; icon: LucideIcon; color: string; title: string; value: React.ReactNode; unit: string;
  line?: string | null; top?: string | null; byYear?: Record<string, number>;
}) {
  return (
    <Link href={href} className="group rounded-2xl border border-[#27272A] bg-[#0D0D0F] p-4 hover:border-[#3F3F46] transition-colors flex flex-col gap-3">
      <div className="flex items-center gap-2.5">
        <span className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0"
              style={{ background: `color-mix(in srgb, ${color} 16%, transparent)`, color }}>
          <Icon size={16} />
        </span>
        <p className="text-sm font-medium flex-1">{title}</p>
        <span className="text-xs text-[#52525B] group-hover:text-[#A1A1AA]">→</span>
      </div>
      <div>
        <p className="text-lg font-semibold tabular-nums">{value} <span className="text-xs font-normal text-[#71717A]">{unit}</span></p>
        {line && <p className="text-xs text-[#71717A] mt-0.5">{line}</p>}
      </div>
      {byYear && <YearBars byYear={byYear} color={color} />}
      {top && <p className="text-xs text-[#A1A1AA] truncate border-t border-[#18181B] pt-2.5">{top}</p>}
    </Link>
  );
}

export default async function DatabasesPage() {
  const year = String(new Date().getFullYear());
  const [r, b, f, so, sh] = await Promise.all([
    api.restaurantStats().catch(() => null),
    booksApi.stats().catch(() => null),
    passengerFlightsApi.stats().catch(() => null),
    songsApi.stats().catch(() => null),
    showsApi.stats().catch(() => null),
  ]);
  const books = b ? Object.values(b.books_per_year).reduce((a, x) => a + x, 0) : null;

  return (
    <main className="max-w-3xl mx-auto px-4 pb-20 pt-8">
      <PageHeader title="Explore" subtitle="What you've read, eaten, flown, listened to and watched"
                  tabs={<ExploreTabs active="/explore/databases" />} />
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <DbCard href="/explore/restaurants" icon={Utensils} color="var(--viz-mid)" title="Restaurants"
                value={n(r?.total)} unit="places"
                line={r ? `${r.by_year[year] ?? 0} this year · avg ${r.avg_rating_mf ?? "—"}/10` : "Dining log with ratings"}
                top={r?.top_rated[0] ? `Best: ${r.top_rated[0].name}${r.top_rated[0].city ? ` · ${r.top_rated[0].city}` : ""} · ${r.top_rated[0].rating_mf}/10` : null}
                byYear={r?.by_year} />
        <DbCard href="/explore/books" icon={BookOpen} color="var(--viz-cad)" title="Books"
                value={n(books)} unit="read"
                line={b ? `${b.current_year.books} this year · ${n(b.current_year.pages)} pages` : "Reading log"}
                top={b?.top_authors[0] ? `Most read: ${b.top_authors[0].author} · ${b.top_authors[0].books} books` : null}
                byYear={b?.books_per_year} />
        <DbCard href="/explore/passenger-flights" icon={Plane} color="var(--viz-spd)" title="Flights as passenger"
                value={n(f?.total)} unit="flights"
                line={f && f.total > 0 ? `${f.distinct_airports} airports · ${n(f.total_hours)} h · €${n(f.total_spent)}` : "Every flight taken as a passenger"}
                top={f?.top_routes[0] ? `Most flown: ${f.top_routes[0].route} · ${f.top_routes[0].flights}×` : null}
                byYear={f?.flights_per_year} />
        <DbCard href="/explore/songs" icon={Music} color="var(--viz-mood)" title="Songs"
                value={n(so?.total_songs)} unit="songs"
                line={so ? `${so.current_year.songs} this year · ${so.current_year.distinct_artists} artists` : "The soundtrack of your days"}
                top={so?.top_artists[0] ? `Top artist: ${so.top_artists[0].artist} · ${so.top_artists[0].songs}` : null}
                byYear={so?.songs_per_year} />
        <DbCard href="/explore/shows" icon={Tv} color="var(--viz-hr)" title="Shows & films"
                value={n(sh?.total)} unit="watched"
                line={sh ? `${sh.by_year[year] ?? 0} this year · avg ${sh.avg_rating_mf ?? "—"}/10` : "What you've watched"}
                top={sh?.top_rated[0] ? `Best: ${sh.top_rated[0].title} · ${sh.top_rated[0].rating_mf}/10` : null}
                byYear={sh?.by_year} />
      </div>
    </main>
  );
}
