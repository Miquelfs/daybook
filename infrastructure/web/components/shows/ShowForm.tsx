"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clapperboard, Film, RefreshCw, Star, Trash2, Tv } from "lucide-react";
import { api, type Contact } from "@/lib/api";
import { showsApi, SHOW_TYPES, type Show, type ShowIn } from "@/lib/shows-api";
import { ContactsPicker } from "@/components/ContactsPicker";
import { localISODate } from "@/lib/dates";

export const SHOW_GENRES = [
  "Drama", "Comedy", "Thriller", "Crime", "Action", "Sci-Fi", "Fantasy", "Romance",
  "Horror", "Animation", "Documentary", "Mystery", "Adventure", "History", "Sport", "Music", "Family",
];

export const SHOW_PLATFORMS = [
  "Netflix", "HBO Max", "Disney+", "Apple TV+", "Amazon Prime", "Movistar+", "Filmin", "Cinema", "YouTube", "Other",
];

const INPUT =
  "w-full bg-[#18181B] border border-[#27272A] rounded-xl px-4 py-3 text-sm text-[#FAFAFA] placeholder:text-[#3F3F46] outline-none focus:border-[#52525B]";
const LABEL = "text-xs text-[#52525B] uppercase tracking-widest mb-2 block";

export function typeIcon(type: string | null | undefined, size = 16) {
  if (type === "show") return <Tv size={size} />;
  if (type === "documentary") return <Clapperboard size={size} />;
  return <Film size={size} />;
}

/** A poster (2:3), or the type's icon on a plain tile while there's none. */
export function Poster({ show, className = "w-10" }: { show: Pick<Show, "cover_url" | "type" | "title">; className?: string }) {
  const [broken, setBroken] = useState(false);
  return (
    <div className={`${className} aspect-[2/3] shrink-0 rounded-md overflow-hidden bg-[#18181B] border border-[#27272A] flex items-center justify-center text-[#52525B]`}>
      {show.cover_url && !broken
        // eslint-disable-next-line @next/next/no-img-element
        ? <img src={show.cover_url} alt={show.title} loading="lazy" className="w-full h-full object-cover" onError={() => setBroken(true)} />
        : typeIcon(show.type)}
    </div>
  );
}

/** 1–5 stars; read-only without onChange. Tapping the current star clears it. */
export function Stars({ value, onChange, size = 14 }: { value: number | null | undefined; onChange?: (v: number | null) => void; size?: number }) {
  const v = value ?? 0;
  return (
    <span className="inline-flex items-center gap-0.5" aria-label={v ? `${v} of 5 stars` : "No rating"}>
      {[1, 2, 3, 4, 5].map((n) => {
        const icon = <Star size={size} className={n <= v ? "fill-[#F59E0B] text-[#F59E0B]" : "text-[#3F3F46]"} />;
        return onChange
          ? <button key={n} type="button" className="p-0.5" onClick={() => onChange(v === n ? null : n)} aria-label={`${n} star${n > 1 ? "s" : ""}`}>{icon}</button>
          : <span key={n}>{icon}</span>;
      })}
    </span>
  );
}

function splitNames(s: string | null | undefined): string[] {
  return (s ?? "").split(",").map((x) => x.trim()).filter(Boolean);
}

interface Props {
  initial?: Show;
  /** The day being viewed — the finish day of a new title. */
  defaultDate?: string;
  onSaved: (show: Show) => void;
  onDeleted?: () => void;
}

export function ShowForm({ initial, defaultDate, onSaved, onDeleted }: Props) {
  const qc = useQueryClient();
  const isEdit = !!initial;

  const [type, setType] = useState(initial?.type ?? "movie");
  const [title, setTitle] = useState(initial?.title ?? "");
  const [end, setEnd] = useState(initial?.date_watched ?? defaultDate ?? localISODate());
  const [multiDay, setMultiDay] = useState(!!initial?.date_started && initial.date_started !== initial.date_watched);
  const [start, setStart] = useState(initial?.date_started ?? "");
  const [genre, setGenre] = useState(initial?.genre ?? "");
  const [platform, setPlatform] = useState(initial?.platform ?? "");
  const [ratingMf, setRatingMf] = useState<number | null>(initial?.rating_mf ?? null);
  const [ratingAd, setRatingAd] = useState<number | null>(initial?.rating_ad ?? null);
  const [notes, setNotes] = useState(initial?.notes ?? "");
  const [people, setPeople] = useState<Contact[]>([]);
  const [freeNames, setFreeNames] = useState<string[]>([]);   // old free-text names with no contact

  // "Watched with" is your People: names stored as on restaurants, matched back to contacts to edit.
  const { data: contacts } = useQuery({ queryKey: ["contacts"], queryFn: () => api.contacts(), staleTime: 5 * 60 * 1000 });
  useEffect(() => {
    if (!contacts || !initial?.companions) return;
    const names = splitNames(initial.companions);
    const found: Contact[] = [], rest: string[] = [];
    for (const n of names) {
      const c = contacts.find((x) => x.name.toLowerCase() === n.toLowerCase());
      if (c) found.push(c); else rest.push(n);
    }
    setPeople(found);
    setFreeNames(rest);
  }, [contacts, initial?.companions]);

  // Until People has loaded, an edit keeps the names it had (never wiped by a quick save).
  const companions = isEdit && !contacts ? (initial?.companions ?? "")
    : [...people.map((p) => p.name), ...freeNames].join(", ");

  const invalidate = (_s?: Show) => {
    qc.invalidateQueries({ queryKey: ["shows"] });
    qc.invalidateQueries({ queryKey: ["show-stats"] });
    qc.invalidateQueries({ queryKey: ["day-shows"] });
    qc.invalidateQueries({ queryKey: ["person"] });
  };

  const save = useMutation({
    mutationFn: () => {
      const startDay = multiDay && start && start !== end ? start : "";
      if (isEdit) {
        return showsApi.update(initial!.id, {
          title: title.trim(), type, date_watched: end || "", date_started: startDay,
          genre: genre || "", platform: platform || "", companions,
          rating_mf: ratingMf, rating_ad: ratingAd, notes: notes.trim(),
        });
      }
      const body: ShowIn = {
        title: title.trim(), type,
        date_watched: end || undefined, date_started: startDay || undefined,
        genre: genre || undefined, platform: platform || undefined,
        companions: companions || undefined,
        rating_mf: ratingMf ?? undefined, rating_ad: ratingAd ?? undefined,
        notes: notes.trim() || undefined,
      };
      return showsApi.create(body);
    },
    onSuccess: (s) => { invalidate(s); onSaved(s); },
  });

  const remove = useMutation({
    mutationFn: () => showsApi.delete(initial!.id),
    onSuccess: () => { invalidate(); onDeleted?.(); },
  });

  const cover = useMutation({
    mutationFn: () => showsApi.refetchCover(initial!.id),
    onSuccess: () => invalidate(),
  });
  const shownCover = cover.data?.cover_url ?? initial?.cover_url ?? null;

  const busy = save.isPending || remove.isPending;
  const badRange = multiDay && start && end && start > end;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex rounded-xl border border-[#27272A] p-1 bg-[#0D0D0F]">
        {SHOW_TYPES.map((t) => (
          <button key={t.value} type="button" onClick={() => setType(t.value)}
            className={`flex-1 flex items-center justify-center gap-1.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              type === t.value ? "bg-[#27272A] text-[#FAFAFA]" : "text-[#52525B] hover:text-[#A1A1AA]"}`}>
            {typeIcon(t.value, 13)}{t.label}
          </button>
        ))}
      </div>

      <div className="flex gap-3 items-start">
        {isEdit && (
          <div className="flex flex-col items-center gap-1.5">
            <Poster show={{ cover_url: shownCover, type, title }} className="w-16" />
            <button type="button" onClick={() => cover.mutate()} disabled={cover.isPending}
              className="inline-flex items-center gap-1 text-[10px] text-[#71717A] hover:text-[#A1A1AA] disabled:opacity-50">
              <RefreshCw size={10} className={cover.isPending ? "animate-spin" : ""} />Cover
            </button>
          </div>
        )}
        <div className="flex-1">
          <label className={LABEL}>Title</label>
          <input type="text" value={title} onChange={(e) => setTitle(e.target.value)}
            placeholder={type === "show" ? "Series title" : "Film title"} className={INPUT} />
          {!isEdit && <p className="text-[11px] text-[#52525B] mt-1.5">The poster is found by its title once saved.</p>}
        </div>
      </div>

      <div>
        <div className="flex items-center justify-between mb-2">
          <label className="text-xs text-[#52525B] uppercase tracking-widest">{multiDay ? "Watched from – to" : "Watched on"}</label>
          <button type="button" onClick={() => { setMultiDay(!multiDay); if (!start) setStart(end); }}
            className="text-[11px] text-[#71717A] hover:text-[#A1A1AA]">
            {multiDay ? "One day" : "Over several days"}
          </button>
        </div>
        {multiDay ? (
          <div className="grid grid-cols-2 gap-2">
            <input type="date" value={start} max={end || undefined} onChange={(e) => setStart(e.target.value)} className={INPUT} />
            <input type="date" value={end} min={start || undefined} onChange={(e) => setEnd(e.target.value)} className={INPUT} />
          </div>
        ) : (
          <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} className={INPUT} />
        )}
        {badRange && <p className="text-[11px] text-rose-400 mt-1.5">The start is after the end.</p>}
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className={LABEL}>Me</label>
          <Stars value={ratingMf} onChange={setRatingMf} size={22} />
        </div>
        <div>
          <label className={LABEL}>Partner</label>
          <Stars value={ratingAd} onChange={setRatingAd} size={22} />
        </div>
      </div>

      <div>
        <label className={LABEL}>Watched with</label>
        <ContactsPicker selected={people} onChange={setPeople} placeholder="Solo, or pick from People" />
        {freeNames.length > 0 && (
          <p className="text-[11px] text-[#71717A] mt-1.5">
            Also: {freeNames.join(", ")} <span className="text-[#52525B]">(not in People)</span>{" "}
            <button type="button" className="text-[#A1A1AA] hover:text-[#FAFAFA]" onClick={() => setFreeNames([])}>remove</button>
          </p>
        )}
      </div>

      <div>
        <label className={LABEL}>Where</label>
        <div className="flex flex-wrap gap-1.5">
          {SHOW_PLATFORMS.map((p) => (
            <button key={p} type="button" onClick={() => setPlatform(platform === p ? "" : p)}
              className={`text-xs px-2.5 py-1 rounded-full border transition-colors ${
                platform === p ? "bg-[#F59E0B]/15 border-[#F59E0B]/60 text-[#F59E0B]" : "border-[#27272A] text-[#71717A] hover:text-[#A1A1AA]"}`}>
              {p}
            </button>
          ))}
        </div>
      </div>

      <div>
        <label className={LABEL}>Genre</label>
        <div className="flex flex-wrap gap-1.5">
          {SHOW_GENRES.map((g) => (
            <button key={g} type="button" onClick={() => setGenre(genre === g ? "" : g)}
              className={`text-xs px-2.5 py-1 rounded-full border transition-colors ${
                genre === g ? "bg-[#F59E0B]/15 border-[#F59E0B]/60 text-[#F59E0B]" : "border-[#27272A] text-[#71717A] hover:text-[#A1A1AA]"}`}>
              {g}
            </button>
          ))}
        </div>
      </div>

      <div>
        <label className={LABEL}>Notes</label>
        <textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Thoughts…"
          className={`${INPUT} resize-none`} />
      </div>

      {save.error && <p className="text-xs text-rose-400">{(save.error as Error).message}</p>}

      <button type="button" disabled={busy || !title.trim() || !!badRange} onClick={() => save.mutate()}
        className="w-full bg-[#F59E0B] hover:bg-[#FBBF24] disabled:opacity-40 text-black font-semibold text-sm rounded-xl py-3 transition-colors">
        {save.isPending ? "Saving…" : isEdit ? "Save changes" : `Add ${type === "show" ? "series" : type === "documentary" ? "documentary" : "film"}`}
      </button>
      {isEdit && (
        <button type="button" disabled={busy}
          onClick={() => { if (confirm(`Delete “${initial!.title}”?`)) remove.mutate(); }}
          className="inline-flex items-center justify-center gap-1 text-xs text-rose-400 hover:text-rose-300">
          <Trash2 size={12} />Delete
        </button>
      )}
    </div>
  );
}
