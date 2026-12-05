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
