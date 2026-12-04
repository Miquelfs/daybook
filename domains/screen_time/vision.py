"""
Fallback reader: Claude reads the Screen Time screenshots when the on-phone OCR doesn't add up.

Only used when you ask for it (the "Read with Claude" link). Returns the same draft as
`screenshot.draft`, or None when ANTHROPIC_API_KEY / the SDK is missing or the call fails.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from datetime import date, timedelta

from domains.screen_time.screenshot import CATEGORIES, class_key, is_site, usage_id

log = logging.getLogger(__name__)

MODEL = os.getenv("SCREEN_VISION_MODEL", "claude-opus-5-5")

_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["date", "total_minutes", "pickups", "notifications", "categories", "apps"],
    "properties": {
        "date": {"type": ["string", "null"], "description": "YYYY-MM-DD of the day shown, null if not shown"},
        "total_minutes": {"type": ["number", "null"]},
        "pickups": {"type": ["integer", "null"]},
        "notifications": {"type": ["integer", "null"]},
        "categories": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["name", "minutes"],
            "properties": {"name": {"type": "string"}, "minutes": {"type": "number"}}}},
        "apps": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["name", "minutes"],
            "properties": {"name": {"type": "string"}, "minutes": {"type": "number"}}}},
    },
}


def _media_type(b: bytes) -> str:
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


def read_images(images: list[bytes], today: date) -> dict | None:
    if not images or not os.getenv("ANTHROPIC_API_KEY", "").strip():
        return None
    try:
        import anthropic
    except ImportError:
        log.warning("screen time vision: `anthropic` SDK not installed")
        return None

    content: list = [{"type": "image", "source": {"type": "base64", "media_type": _media_type(b),
                                                   "data": base64.standard_b64encode(b).decode()}}
                     for b in images]
    content.append({"type": "text", "text": (
        f"These are iOS Screen Time screenshots (Day view) of one day; today is {today.isoformat()} "
        "(\"Yesterday\" means the day before). Read: the day shown, the total screen time in minutes, "
        "total pickups, total notifications, the category times shown under the chart, and every app "
        "or website row of Most Used with its time in minutes (keep names exactly as written, websites "
        "as their domain). Use null for anything not visible; never estimate a number that isn't shown.")})
    try:
        from domains.money.receipt_vision import create
        resp = create(
            anthropic.Anthropic(),
            model=MODEL,
            max_tokens=16000,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": _SCHEMA}},
            messages=[{"role": "user", "content": content}],
        )
    except Exception as e:  # noqa: BLE001 — any failure means "type it instead"
        log.warning("screen time vision failed: %s: %s", type(e).__name__, e)
        return None
    if resp.stop_reason != "end_turn":
        log.warning("screen time vision stopped early (%s)", resp.stop_reason)
        return None
    raw = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        log.warning("screen time vision returned invalid JSON: %s", raw[:200])
        return None

    apps: dict[str, dict] = {}
    for a in data.get("apps") or []:
        name, minutes = (a.get("name") or "").strip(), float(a.get("minutes") or 0)
        if not name or minutes <= 0:
            continue
        uid = usage_id(name)
        if uid not in apps or minutes > apps[uid]["minutes"]:
            apps[uid] = {"id": uid, "name": name, "kind": "site" if is_site(name) else "app",
                         "key": class_key(name), "minutes": round(minutes, 1)}
    canon = {v: v for v in CATEGORIES.values()}
    cats = [{"name": CATEGORIES.get(c["name"].lower(), canon.get(c["name"], c["name"])),
             "minutes": round(float(c["minutes"]), 1)} for c in data.get("categories") or [] if c.get("minutes")]
    found = bool(data.get("date"))
    return {
        "date": data.get("date") or (today - timedelta(days=1)).isoformat(),
        "date_found": found,
        "total_minutes": data.get("total_minutes"),
        "pickups": data.get("pickups"),
        "notifications": data.get("notifications"),
        "categories": sorted(cats, key=lambda c: -c["minutes"]),
        "apps": sorted(apps.values(), key=lambda a: -a["minutes"]),
        "warnings": [] if found else ["No date on the screenshot — assumed yesterday."],
        "source": "claude",
    }
