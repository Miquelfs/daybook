"""chess.com public API (no auth): monthly game archives + rating stats.

Etiquette (SPEC §3.1): one request at a time, a generic User-Agent (nothing personal), back off on 429.
A month is only re-read while it isn't complete; the open month is asked with its ETag, so an hour
with no new game costs one 304.

`parse_game` is pure (API JSON → games row) so the tests cover it without the network.
"""

from __future__ import annotations

import json
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = "https://api.chess.com/pub/player"
HEADERS = {"User-Agent": "daybook-chess/1.0 (personal training log)"}
DRAW_CODES = {"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"}

_CLK = re.compile(r"\[%clk (\d+):(\d+):(\d+(?:\.\d+)?)\]")
_HEADER = re.compile(r'^\[(\w+) "([^"]*)"\]', re.M)
_MOVE_NO = re.compile(r"(?<![\d.])(\d+)\.(?!\.)")


# ── Parsing ───────────────────────────────────────────────────────────────────

def pgn_headers(pgn: str | None) -> dict[str, str]:
    return dict(_HEADER.findall(pgn or ""))


def clocks(pgn: str | None) -> list[float]:
    """Seconds left after every move, in move order (white, black, white…)."""
    return [int(h) * 3600 + int(m) * 60 + float(s) for h, m, s in _CLK.findall(pgn or "")]


def _iso(d: str | None, t: str | None) -> str | None:
    """'2026.12.14' + '14:27:45' → '2026-12-14T14:27:45Z'."""
    if not d or not t or "?" in d:
        return None
    try:
        return datetime.strptime(f"{d} {t}", "%Y.%m.%d %H:%M:%S").strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def opening_name(eco_url: str | None) -> str | None:
    """'…/openings/Scotch-Game-3...exd4-4.Nxd4' → 'Scotch Game'."""
    if not eco_url:
        return None
    name = eco_url.rstrip("/").rsplit("/", 1)[-1]
    name = re.split(r"-\d", name)[0]
    return " ".join(name.split("-")[:5]) or None


def result_of(me: dict) -> tuple[str, str]:
    """(win/draw/loss, how) from my side of the game. `how` is the loser's / drawer's code."""
    code = me.get("result") or ""
    if code == "win":
        return "win", ""
    if code in DRAW_CODES:
        return "draw", code
    return "loss", code


def parse_game(game: dict, account: str, fetched_at: str | None = None) -> dict:
    white, black = game.get("white") or {}, game.get("black") or {}
    me_white = (white.get("username") or "").lower() == account.lower()
    me, opp = (white, black) if me_white else (black, white)
    result, how = result_of(me)
    if result == "win":
        how = opp.get("result") or ""
    pgn = game.get("pgn")
    h = pgn_headers(pgn)
    clk = clocks(pgn)
    mine, theirs = (clk[0::2], clk[1::2]) if me_white else (clk[1::2], clk[0::2])
    if clk:
        n_moves = (len(clk) + 1) // 2
    else:
        nums = [int(n) for n in _MOVE_NO.findall(pgn.split("\n\n", 1)[-1])] if pgn else []
        n_moves = max(nums) if nums else 0

    end_time = int(game["end_time"])
    end_utc = datetime.fromtimestamp(end_time, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    start_utc = _iso(h.get("UTCDate") or h.get("Date"), h.get("UTCTime") or h.get("StartTime"))
    daily = game.get("time_class") == "daily" or str(game.get("time_control", "")).startswith("1/")
    duration = None
    if start_utc and not daily:
        start = datetime.strptime(start_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        secs = end_time - int(start.timestamp())
        duration = secs if 0 <= secs <= 6 * 3600 else None
    if duration is None and not daily:
        start_utc = None   # an inconsistent header is worse than none

    return {
        "url": game["url"],
        "account": account,
        "end_time": end_time,
        "start_utc": start_utc,
        "end_utc": end_utc,
        "duration_s": duration,
        "time_class": game.get("time_class"),
        "time_control": str(game.get("time_control")) if game.get("time_control") is not None else None,
        "rules": game.get("rules"),
        "rated": int(bool(game.get("rated", False))),
        "my_color": "white" if me_white else "black",
        "my_rating": me.get("rating"),
        "opp_rating": opp.get("rating"),
        "opp_name": opp.get("username"),
        "result": result,
        "how": how,
        "eco_url": game.get("eco"),
        "opening": opening_name(game.get("eco")),
        "n_moves": n_moves,
        "my_clock_end": mine[-1] if mine else None,
        "opp_clock_end": theirs[-1] if theirs else None,
        "pgn": pgn,
        "fetched_at": fetched_at,
    }


def parse_stats(stats: dict) -> dict:
    def last(k):
        return ((stats.get(k) or {}).get("last") or {}).get("rating")
    return {
        "rapid": last("chess_rapid"), "blitz": last("chess_blitz"), "bullet": last("chess_bullet"),
        "daily": last("chess_daily"),
        "rapid_best": (((stats.get("chess_rapid") or {}).get("best")) or {}).get("rating"),
    }


# ── HTTP ──────────────────────────────────────────────────────────────────────

class Client:
    """Serial GETs with back-off, stdlib only (runs with plain python3 on the Mac too).
    `get` returns (status, json | None, etag). `opener(url, headers) -> (status, body, headers)` is
    swappable for the tests."""

    def __init__(self, opener=None, sleep=time.sleep, timeout: float = 30, retries: int = 5):
        self.open = opener or (lambda url, headers: _urlopen(url, headers, timeout))
        self.sleep = sleep
        self.retries = retries

    def get(self, url: str, etag: str | None = None) -> tuple[int, dict | None, str | None]:
        headers = dict(HEADERS)
        if etag:
            headers["If-None-Match"] = etag
        for attempt in range(self.retries):
            status, body, rh = self.open(url, headers)
            if status == 429 or status >= 500:
                self.sleep(2 ** attempt)
                continue
            if status == 304:
                return 304, None, etag
            if status == 404:
                return 404, None, None
            if status >= 400:
                raise RuntimeError(f"chess.com answered {status}: {url}")
            return status, json.loads(body), rh.get("ETag") or rh.get("etag")
        raise RuntimeError(f"chess.com kept refusing: {url}")

    def archives(self, user: str) -> list[str]:
        _, data, _ = self.get(f"{API}/{user}/games/archives")
        return (data or {}).get("archives", [])

    def stats(self, user: str) -> dict | None:
        _, data, _ = self.get(f"{API}/{user}/stats")
        return data


_SSL: ssl.SSLContext | None = None


def _ssl() -> ssl.SSLContext:
    """Verified TLS. The python.org Python on a Mac ships no CA store; fall back to the system's."""
    global _SSL
    if _SSL is None:
        _SSL = ssl.create_default_context()
        if not _SSL.cert_store_stats().get("x509_ca") and os.path.exists("/etc/ssl/cert.pem"):
            _SSL.load_verify_locations("/etc/ssl/cert.pem")
    return _SSL


def _urlopen(url: str, headers: dict, timeout: float = 30) -> tuple[int, bytes, dict]:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl()) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b"", dict(e.headers or {})
