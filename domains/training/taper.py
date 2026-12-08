"""
How deep the taper before the A race is — the plan's own, or a lighter one you switch on.

The template's last weeks cut volume hard (the 312: ~63 % of the peak week two weeks out, ~38 % the
week after, then race week). Ridden in full that sheds a lot of fitness on the way to race day; when
the readiness card shows race-eve fitness falling well below the peak, a lighter taper keeps more:

  light   13–19 days out ×1.2, 6–12 days out ×1.35 — intensity unchanged; race week as planned.

It scales the session lengths the re-plan gives (reflow.base_eff), so the plan, the pushes and the
projection all follow; a length set on purpose (eff_override: a recovery week) is left alone.
"""

from __future__ import annotations

from datetime import date

MODES = ("standard", "light")
LIGHT = ((13, 19, 1.2), (6, 12, 1.35))


def factor(mode: str | None, day: date, race: date) -> float:
    if mode != "light":
        return 1.0
    out = (race - day).days
    return next((f for lo, hi, f in LIGHT if lo <= out <= hi), 1.0)


def mode_of(goal) -> str:
    return (goal["taper"] if "taper" in goal.keys() else None) or "standard"
