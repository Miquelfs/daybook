"""
Names in Screen Time screenshots: one key per thing you use (the Instagram app and instagram.com share a
class and a trend), row ids, and Apple's categories in English / Spanish / Catalan. Claude reads the
screenshots (`vision.py`); this keeps what it returns consistent across days.
"""

from __future__ import annotations

import re
import unicodedata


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


# Daybook itself, as Screen Time lists the home-screen web app: by the address it was opened from
# (the Pi's Tailscale IP, daybook-pi, its MagicDNS name) or its name. iOS keeps counting a web app
# left in front while the phone is locked — a whole night of it — so Daybook's own time isn't counted.
_DAYBOOK = re.compile(r"^(100\.\d{1,3}\.\d{1,3}\.\d{1,3}|daybook(-pi)?(\.[a-z0-9.-]+)?)(:\d+)?$")


def is_daybook(name: str) -> bool:
    return bool(_DAYBOOK.match(norm(name).replace(" ", "")))


def without_daybook(total: float | None, categories: list[dict], apps: list[dict]) -> tuple[float | None, list[dict], list[dict], float]:
    """(total, categories, apps, minutes left out): Daybook's own row goes, and its minutes come off the
    total and off Apple's "Other" (where a web app is counted) when they fit there."""
    own = sum(a.get("minutes") or 0 for a in apps if is_daybook(a.get("name") or ""))
    if not own:
        return total, categories, apps, 0.0
    apps = [a for a in apps if not is_daybook(a.get("name") or "")]
    listed = sum(a.get("minutes") or 0 for a in apps)
    if total is not None:
        total = round(max(listed, total - own), 1)
    cats = []
    for c in categories:
        if c.get("name") == "Other" and (c.get("minutes") or 0) >= own - 1:
            c = {**c, "minutes": round(max(0.0, c["minutes"] - own), 1)}
        if c.get("minutes"):
            cats.append(c)
    return total, cats, apps, round(own, 1)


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
