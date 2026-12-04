"""
Read an iOS Screen Time screenshot from its OCR words — no AI.

The phone runs OCR (Tesseract in the browser) and sends every word with its box; this module turns
them into the day's numbers. The Day view is always the same layout, so position does the work:

- the biggest duration on the page is the day's total;
- a duration with a category name right above it (the legend under the chart) is a category;
- a duration on the right half with a name to its left is an app / website row (Most Used);
- a plain number under "Pickups" / "Notifications" is that count;
- "Yesterday" / "Today" / "3 December" in the header is the date.

English, Spanish and Catalan labels and duration formats ("1h 2m", "1 h 2 min"). Several screenshots
of the same day merge (the list continues below the first one; overlapping rows count once).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

# ── Text helpers ──────────────────────────────────────────────────────────────


def norm(s: str) -> str:
    """Lowercase, accents stripped, spaces squeezed."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.lower()).strip()


_SITE = re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}$")
_ALIASES = {"twitter": "x", "xtwitter": "x", "googlemaps": "maps", "applemaps": "maps",
            "whatsappmessenger": "whatsapp", "youtubeapp": "youtube"}


def is_site(name: str) -> bool:
    return bool(_SITE.match(norm(name).replace(" ", "")))


def class_key(name: str) -> str:
    """One key per thing you use, so the Instagram app and instagram.com share a class and a trend."""
    n = norm(name).replace(" ", "")
    if _SITE.match(n):
        parts = [p for p in n.split(".") if p not in ("www", "m", "mobile", "web", "app")]
        n = parts[-2] if len(parts) >= 2 else parts[0]
    n = re.sub(r"[^a-z0-9]+", "", n)
    return _ALIASES.get(n, n)


def usage_id(name: str) -> str:
    """Row id in screen_app_usage: the app or the site as Screen Time listed it."""
    n = norm(name).replace(" ", "") if is_site(name) else class_key(name)
    return f"site:{n}" if is_site(name) else f"app:{n}"


# ── Durations ─────────────────────────────────────────────────────────────────

_H = r"(?:h|hr|hrs|hora|horas|hores)"
_M = r"(?:m|min|mins|minuto|minutos|minut|minuts)"
_S = r"(?:s|seg|sec)"
_END = r"(?![a-z])"          # not \b: "5h29m" has no word break between "h" and "2"
_DUR_BODY = rf"(?:(\d{{1,2}})\s*{_H}{_END}\.?)?\s*(?:(\d{{1,2}})\s*{_M}{_END}\.?)?\s*(?:(\d{{1,2}})\s*{_S}{_END}\.?)?"
_DUR_FULL = re.compile(rf"^{_DUR_BODY}$")
_DUR_TAIL = re.compile(rf"^(.*?\S)\s+((?:\d{{1,2}}\s*{_H}{_END}\.?\s*)?(?:\d{{1,2}}\s*{_M}{_END}\.?\s*)?(?:\d{{1,2}}\s*{_S}{_END}\.?)?)$")
# OCR swaps in a letter for a digit next to a unit (text is lowercased first): "lh 2m", "sh 29m", "1h om".
_OCR_DIGIT = re.compile(rf"(?<![a-z])([0-9olit|szbg]{{1,2}})(?=\s*(?:{_H}|{_M}){_END})")
_TRAIL = re.compile(r"[\s>›»)\]}·.,:;|]+$")


def _fix_digits(text: str) -> str:
    def sub(m: re.Match) -> str:
        return m.group(1).translate(str.maketrans({"o": "0", "l": "1", "i": "1", "t": "1", "|": "1",
                                                   "s": "5", "z": "2", "b": "8", "g": "9"}))
    return _OCR_DIGIT.sub(sub, text)


def parse_duration(text: str) -> float | None:
    """Minutes in "1h 2m" / "1 h 2 min" / "45m" / "30s", else None."""
    t = _fix_digits(_TRAIL.sub("", norm(text)))
    if not t or not re.search(r"\d", t):
        return None
    m = _DUR_FULL.match(t)
    if not m or not any(m.groups()):
        return None
    h, mi, s = (int(g) if g else 0 for g in m.groups())
    if mi >= 60 or s >= 60 or h > 24:
        return None
    return h * 60 + mi + s / 60


def split_tail_duration(text: str) -> tuple[str, float] | None:
    """"Instagram 1h 2m" → ("Instagram", 62) when OCR read a row as one piece."""
    t = _fix_digits(_TRAIL.sub("", norm(text)))
    m = _DUR_TAIL.match(t)
    if not m:
        return None
    minutes = parse_duration(m.group(2))
    if minutes is None:
        return None
    # keep the original casing of the label
    words = text.split()
    label_words = len(m.group(1).split())
    return " ".join(words[:label_words]).strip(" -–·"), minutes


# ── Vocabulary ────────────────────────────────────────────────────────────────

CATEGORIES = {
    "social": "Social", "redes sociales": "Social", "xarxes socials": "Social",
    "entertainment": "Entertainment", "entretenimiento": "Entertainment", "entreteniment": "Entertainment",
    "productivity & finance": "Productivity & Finance", "productivity and finance": "Productivity & Finance",
    "productividad y finanzas": "Productivity & Finance", "productivitat i finances": "Productivity & Finance",
    "productivity": "Productivity & Finance", "productividad": "Productivity & Finance", "productivitat": "Productivity & Finance",
    "games": "Games", "juegos": "Games", "jocs": "Games",
    "education": "Education", "educacion": "Education", "educacio": "Education",
    "creativity": "Creativity", "creatividad": "Creativity", "creativitat": "Creativity",
    "health & fitness": "Health & Fitness", "salud y forma fisica": "Health & Fitness", "salut i forma fisica": "Health & Fitness",
    "information & reading": "Information & Reading", "informacion y lectura": "Information & Reading",
    "informacio i lectura": "Information & Reading", "reading & reference": "Information & Reading",
    "shopping & food": "Shopping & Food", "compras y comida": "Shopping & Food", "compres i menjar": "Shopping & Food",
    "travel": "Travel", "viajes": "Travel", "viatges": "Travel",
    "utilities": "Utilities", "utilidades": "Utilities", "utilitats": "Utilities",
    "other": "Other", "otros": "Other", "otras": "Other", "altres": "Other",
}

_YESTERDAY = {"yesterday", "ayer", "ahir"}
_TODAY = {"today", "hoy", "avui"}
_WEEK_VIEW = ("daily average", "promedio diario", "media diaria", "mitjana diaria")
_PICKUPS = ("pickups", "total pickups", "desbloqueos", "recogidas", "levantamientos", "activaciones",
            "aixecaments", "desbloquejos")
_NOTIFS = ("notifications", "notificaciones", "notificacions")
_STOP = ("screen time", "tiempo de uso", "temps d'us", "temps dus", "updated", "actualizado", "actualitzat",
         "most used", "mas usad", "mas utilizad", "mes usad", "mes utilitzad", "show categories", "show apps",
         "mostrar categorias", "mostrar apps", "mostra categories", "mostra apps", "limits", "limites", "limits",
         "daily average", "promedio", "mitjana", "first pickup", "primer", "primera", "week", "semana", "setmana",
         "day", "dia", "total", "see all", "ver toda", "veure", "category", "categoria")

_MONTHS = {
    "january": 1, "jan": 1, "enero": 1, "ene": 1, "gener": 1, "gen": 1,
    "february": 2, "feb": 2, "febrero": 2, "febrer": 2,
    "march": 3, "mar": 3, "marzo": 3, "marc": 3,
    "april": 4, "apr": 4, "abril": 4, "abr": 4,
    "may": 5, "mayo": 5, "maig": 5,
    "june": 6, "jun": 6, "junio": 6, "juny": 6,
    "july": 7, "jul": 7, "julio": 7, "juliol": 7,
    "august": 8, "aug": 8, "agosto": 8, "ago": 8, "agost": 8,
    "september": 9, "sep": 9, "sept": 9, "septiembre": 9, "setiembre": 9, "setembre": 9, "set": 9,
    "october": 10, "oct": 10, "octubre": 10,
    "november": 11, "nov": 11, "noviembre": 11, "novembre": 11,
    "december": 12, "dec": 12, "diciembre": 12, "dic": 12, "desembre": 12, "des": 12,
}


def _category(label: str) -> str | None:
    n = norm(label).replace(" and ", " & ").strip(" .:")
    return CATEGORIES.get(n) or CATEGORIES.get(n.replace(" & ", " and "))


def _is_stop(label: str) -> bool:
    n = norm(label)
    return any(n.startswith(s) for s in _STOP) or n in _YESTERDAY or n in _TODAY


def _label_ok(label: str) -> bool:
    n = norm(label)
    return (len(n) >= 2 and re.search(r"[a-z]", n) is not None and not _is_stop(label)
            and not re.fullmatch(r"[\d\s:.,%]+", n))


def parse_date(text: str, today: date) -> date | None:
    n = norm(text).strip(" ,.")
    if n in _YESTERDAY:
        return today - timedelta(days=1)
    if n in _TODAY:
        return today
    m = (re.search(r"(\d{1,2})(?:\s+de|\s+d')?\s+([a-z]{3,10})\b", n)
         or re.search(r"\b([a-z]{3,10})\.?\s+(\d{1,2})\b", n))
    if not m:
        return None
    a, b = m.groups()
    day_s, month_s = (a, b) if a.isdigit() else (b, a)
    month = _MONTHS.get(month_s.rstrip("."))
    if not month:
        return None
    try:
        d = date(today.year, month, int(day_s))
    except ValueError:
        return None
    return d.replace(year=d.year - 1) if d > today else d


# ── Layout ────────────────────────────────────────────────────────────────────


class Seg:
    """A run of words on one line, with the box around them."""

    def __init__(self, words: list[dict]):
        self.words = words
        self.text = " ".join(w["text"] for w in words).strip()
        self.x0 = min(w["x0"] for w in words)
        self.x1 = max(w["x1"] for w in words)
        self.y0 = min(w["y0"] for w in words)
        self.y1 = max(w["y1"] for w in words)

    @property
    def h(self) -> float:
        return max(1.0, self.y1 - self.y0)

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2


def _clean_words(words: list[dict]) -> list[dict]:
    out = []
    for w in words:
        t = (w.get("text") or "").strip()
        if not t:
            continue
        try:
            box = {k: float(w[k]) for k in ("x0", "y0", "x1", "y1")}
        except (KeyError, TypeError, ValueError):
            continue
        if box["x1"] <= box["x0"] or box["y1"] <= box["y0"]:
            continue
        out.append({"text": t, **box})
    return out


def segments(words: list[dict]) -> list[Seg]:
    """Words → lines (by vertical overlap) → segments (split at wide gaps)."""
    words = sorted(_clean_words(words), key=lambda w: (w["y0"] + w["y1"]) / 2)
    lines: list[list[dict]] = []
    for w in words:
        yc, h = (w["y0"] + w["y1"]) / 2, w["y1"] - w["y0"]
        for line in reversed(lines[-3:]):
            lyc = sum((x["y0"] + x["y1"]) / 2 for x in line) / len(line)
            lh = max(x["y1"] - x["y0"] for x in line)
            if abs(yc - lyc) <= 0.45 * max(h, lh):
                line.append(w)
                break
        else:
            lines.append([w])
    segs: list[Seg] = []
    for line in lines:
        line.sort(key=lambda w: w["x0"])
        cur = [line[0]]
        for w in line[1:]:
            h = max(cur[-1]["y1"] - cur[-1]["y0"], w["y1"] - w["y0"])
            if w["x0"] - cur[-1]["x1"] > 1.6 * h:
                segs.append(Seg(cur))
                cur = [w]
            else:
                cur.append(w)
        segs.append(Seg(cur))
    return segs


def _median(xs: list[float]) -> float:
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else 1.0


def read_page(words: list[dict], width: float, height: float, today: date) -> dict:
    """One screenshot → what it shows (any field may be missing)."""
    segs = segments(words)
    out: dict = {"date": None, "total_minutes": None, "categories": {}, "apps": {},
                 "pickups": None, "notifications": None, "week_view": False}
    if not segs:
        return out
    width = width or max(s.x1 for s in segs)
    height = height or max(s.y1 for s in segs)
    med_h = _median([s.h for s in segs])

    durs: list[tuple[Seg, float]] = []
    texts: list[Seg] = []
    rows: list[tuple[Seg, str, float]] = []    # a label + duration read as one segment
    for s in segs:
        m = parse_duration(s.text)
        if m is not None:
            durs.append((s, m))
            continue
        tail = split_tail_duration(s.text)
        if tail and _label_ok(tail[0]) and s.x1 > 0.6 * width:
            rows.append((s, tail[0], tail[1]))
            continue
        texts.append(s)

    for s in texts:
        n = norm(s.text)
        if any(n.startswith(k) for k in _WEEK_VIEW):
            out["week_view"] = True
        if out["date"] is None and s.yc < 0.4 * height:
            d = parse_date(s.text, today)
            if d and (n in _YESTERDAY or n in _TODAY or len(n) <= 30):
                out["date"] = d.isoformat()

    # Total: the one big duration (the header number), clearly larger than the text around it.
    big = [(s, m) for s, m in durs if s.h >= 1.6 * med_h and m > 0]
    total_seg = None
    if not big:
        # No clearly bigger number (a cropped or scaled screenshot): the top-most sizeable duration in
        # the header, if nothing names it as a category.
        big = [(s, m) for s, m in durs if s.yc < 0.45 * height and s.h >= 1.2 * med_h and m > 0]
        big = sorted(big, key=lambda sm: sm[0].y0)[:1]
    if big:
        total_seg, total = max(big, key=lambda sm: (sm[0].h, -sm[0].y0))
        out["total_minutes"] = round(total, 1)

    def label_above(d: Seg) -> Seg | None:
        best = None
        for t in texts:
            gap = d.y0 - t.y1
            if -0.3 * d.h <= gap <= 1.5 * d.h and t.x0 < d.x1 and t.x1 > d.x0 - d.h:
                if best is None or gap < d.y0 - best.y1:
                    best = t
        return best

    def label_left(d: Seg) -> Seg | None:
        best, best_score = None, None
        for t in texts:
            if t.x1 > d.x0 + 0.2 * d.h or not _label_ok(t.text):
                continue
            dy = d.yc - t.yc          # names sit at or above the time's line in Most Used rows
            if -0.8 * d.h <= dy <= 1.8 * d.h:
                score = abs(dy) + 0.01 * (d.x0 - t.x1)
                if best_score is None or score < best_score:
                    best, best_score = t, score
        return best

    for s, m in durs:
        if s is total_seg or m <= 0:
            continue
        above = label_above(s)
        if above is not None and _category(above.text):
            cat = _category(above.text)
            out["categories"][cat] = max(out["categories"].get(cat, 0), round(m, 1))
            continue
        if s.xc < 0.55 * width:
            continue
        left = label_left(s)
        if left is None:
            continue
        cat = _category(left.text)
        if cat:      # "Show categories" turns the Most Used list into categories
            out["categories"][cat] = max(out["categories"].get(cat, 0), round(m, 1))
        else:
            _add_app(out["apps"], left.text, m)
    for _s, label, m in rows:
        cat = _category(label)
        if cat:
            out["categories"][cat] = max(out["categories"].get(cat, 0), round(m, 1))
        else:
            _add_app(out["apps"], label, m)

    out["pickups"] = _count_under(segs, _PICKUPS)
    out["notifications"] = _count_under(segs, _NOTIFS)
    return out


def _clean_name(label: str) -> str:
    name = re.sub(r"^[^\w]+|[^\w.)]+$", "", label.strip())     # icon glyphs OCR'd as punctuation
    name = re.sub(r"^[a-z0-9]{1,2}\s+(?=[A-Z])", "", name)       # a stray glyph before the name
    return name.strip()


def _add_app(apps: dict, label: str, minutes: float) -> None:
    name = _clean_name(label)
    if not name or len(name) < 2:
        return
    uid = usage_id(name)
    prev = apps.get(uid)
    if prev is None or minutes > prev["minutes"]:
        apps[uid] = {"id": uid, "name": name, "kind": "site" if is_site(name) else "app",
                     "key": class_key(name), "minutes": round(minutes, 1)}


def _count_under(segs: list[Seg], keys: tuple[str, ...]) -> int | None:
    """The plain number that goes with a section header ("Pickups" → 54)."""
    for a in segs:
        n = norm(a.text)
        if not any(n == k or n.startswith(k + " ") or n.endswith(" " + k) for k in keys):
            continue
        # same line, right of the label ("Total Pickups   54")
        cands = [s for s in segs if s is not a and re.fullmatch(r"\d{1,4}", s.text.strip().replace(",", ""))
                 and ((abs(s.yc - a.yc) <= a.h and s.x0 > a.x1)
                      or (0 <= s.y0 - a.y1 <= 6 * a.h))]
        if cands:
            best = max(cands, key=lambda s: (s.h, -(s.y0 - a.y1)))
            return int(best.text.strip().replace(",", ""))
    return None


def merge(pages: list[dict]) -> dict:
    """Several screenshots of one day → one draft."""
    out: dict = {"date": None, "total_minutes": None, "categories": {}, "apps": {},
                 "pickups": None, "notifications": None, "week_view": False}
    for p in pages:
        for k in ("date", "total_minutes", "pickups", "notifications"):
            if out[k] is None and p.get(k) is not None:
                out[k] = p[k]
        out["week_view"] = out["week_view"] or p.get("week_view", False)
        for c, m in p.get("categories", {}).items():
            out["categories"][c] = max(out["categories"].get(c, 0), m)
        for uid, a in p.get("apps", {}).items():
            if uid not in out["apps"] or a["minutes"] > out["apps"][uid]["minutes"]:
                out["apps"][uid] = a
    return out


def draft(pages: list[dict], today: date) -> dict:
    """OCR of each screenshot ({width, height, words}) → the draft the user checks before saving."""
    read = [read_page(p.get("words") or [], float(p.get("width") or 0), float(p.get("height") or 0), today)
            for p in pages]
    m = merge(read)
    apps = sorted(m["apps"].values(), key=lambda a: -a["minutes"])
    cats = [{"name": c, "minutes": v} for c, v in sorted(m["categories"].items(), key=lambda kv: -kv[1])]
    warnings = []
    if m["week_view"]:
        warnings.append("This looks like the Week view — open Day so the numbers are one day's.")
    if m["total_minutes"] is None:
        warnings.append("Couldn't find the day's total — add the top screenshot or type it.")
    if not apps:
        warnings.append("No apps found — add the screenshot with the Most Used list.")
    listed = sum(a["minutes"] for a in apps)
    if m["total_minutes"] and listed > m["total_minutes"] * 1.05 + 1:
        warnings.append("The apps add up to more than the total — check the numbers.")
    if m["date"] is None:
        warnings.append("No date on the screenshot — assumed yesterday.")
    return {
        "date": m["date"] or (today - timedelta(days=1)).isoformat(),
        "date_found": m["date"] is not None,
        "total_minutes": m["total_minutes"],
        "pickups": m["pickups"],
        "notifications": m["notifications"],
        "categories": cats,
        "apps": apps,
        "warnings": warnings,
        "source": "ocr",
        # what each screenshot gave — tells a screenshot that wasn't read from one that had nothing
        "pages": [{"words": len(p.get("words") or []), "total": r["total_minutes"] is not None,
                   "apps": len(r["apps"]), "categories": len(r["categories"]), "date": r["date"]}
                  for p, r in zip(pages, read)],
    }
