"""One game → one row per MY move (chess.db `moves`) + its `game_metrics` (SPEC §6.2–6.3, §9.4).

Port of ~/Desktop/chess/analyze.py, with the spec's additions: punished, decisive blunder, missed
mates, fast blunders, rule flags. The evaluator is passed in — `evaluate(board) -> [{move, cp, mate,
pv}]` from the side to move's point of view, best first — so tests use recorded evaluations and
`make test` needs no Stockfish.
"""

from __future__ import annotations

import io
import json
import math
from typing import Callable

import chess
import chess.pgn

Evaluate = Callable[[chess.Board], list]

PIECE_VAL = {chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
MATE = 10000


def wc(cp: float) -> float:
    """Win chance in [−1, 1] (Lichess formula), from the cp's point of view."""
    return 2 / (1 + math.exp(-0.00368208 * cp)) - 1


def label(loss: float) -> str:
    return "blunder" if loss >= 0.3 else "mistake" if loss >= 0.2 else "inaccuracy" if loss >= 0.1 else "ok"


def phase(board: chess.Board, move_no: int) -> str:
    material = sum(PIECE_VAL.get(p.piece_type, 0) for p in board.piece_map().values())
    if material <= 26:
        return "endgame"
    return "opening" if move_no <= 12 else "middlegame"


def san_line(board: chess.Board, pv, n: int = 6) -> str:
    b, out = board.copy(), []
    for m in pv[:n]:
        if m not in b.legal_moves:
            break
        out.append(b.san(m))
        b.push(m)
    return " ".join(out)


def _terminal_cp(board: chess.Board, me: bool) -> int:
    if board.is_checkmate():
        return -MATE if board.turn == me else MATE
    return 0


def analyse_game(evaluate: Evaluate, game: dict, run_key: str) -> tuple[list[dict], dict]:
    """game: a chess.db games row (pgn, my_color, url, time_control, result, my_clock_end)."""
    pg = chess.pgn.read_game(io.StringIO(game["pgn"]))
    me = chess.WHITE if game["my_color"] == "white" else chess.BLACK
    nodes = list(pg.mainline())
    start = pg.board()
    try:
        base = int(str(game.get("time_control") or "600").split("+")[0])
    except ValueError:
        base = 600

    # every position once: evals[i] = position before ply i+1 (i = 0..n)
    boards, evals = [], []
    b = start.copy()
    for k in range(len(nodes) + 1):
        boards.append(b.copy())
        if b.is_game_over():
            evals.append(None)
        else:
            evals.append(evaluate(b))
        if k < len(nodes):
            b.push(nodes[k].move)

    def my_cp(i: int) -> int:
        e = evals[i]
        if e is None:
            return _terminal_cp(boards[i], me)
        if not e:                       # the engine skipped this position: carry the last evaluation
            return my_cp(i - 1) if i > 0 else 0
        top = e[0]["cp"]
        return top if boards[i].turn == me else -top

    rows = []
    prev_clock = float(base)
    for i, node in enumerate(nodes):
        pos = boards[i]
        if pos.turn != me:
            continue
        before, after = my_cp(i), my_cp(i + 1)
        loss = max(0.0, wc(before) - wc(after))
        opp_blundered = punished = 0
        if i >= 1:
            swing = wc(my_cp(i)) - wc(my_cp(i - 1))
            if swing >= 0.3:
                opp_blundered = 1
                punished = int(wc(after) >= wc(my_cp(i - 1)) + 0.7 * swing)
        after_pos = boards[i + 1]
        reply = evals[i + 1][0]["pv"] if evals[i + 1] else []
        best_pv = evals[i][0]["pv"] if evals[i] else []
        clk = node.clock()
        think = (prev_clock - clk) if clk is not None else None
        if clk is not None:
            prev_clock = clk
        rows.append({
            "url": game["url"], "ply": i + 1, "run_key": run_key, "move_no": pos.fullmove_number, "fen": pos.fen(),
            "played_san": pos.san(node.move), "played_uci": node.move.uci(),
            "best_uci": best_pv[0].uci() if best_pv else None, "best_line": san_line(pos, best_pv),
            "reply_line": san_line(after_pos, reply), "cp_before": before, "cp_after": after,
            "wc_loss": round(loss, 3), "label": label(loss), "phase": phase(pos, pos.fullmove_number),
            "clock_left": clk, "think_time": round(think, 1) if think is not None else None,
            "reply_captures": int(bool(reply) and after_pos.is_capture(reply[0])),
            "opp_blundered": opp_blundered, "punished": punished,
        })
    return rows, game_metrics(rows, game, nodes, start, me, run_key)


def opening_habits(nodes, start: chess.Board, me: bool) -> list[str]:
    """TRAINING_PLAN rule 5: no …f6/f3 or g4/…g5 before move 12 (not captures), no queen out before move 6,
    castled by move 10."""
    out, b, castled, my_moves = [], start.copy(), False, 0
    for node in nodes:
        m = node.move
        if b.turn == me:
            my_moves += 1
            no = b.fullmove_number
            piece = b.piece_at(m.from_square)
            if piece and piece.piece_type == chess.PAWN and not b.is_capture(m) and no <= 12:
                dest = chess.square_name(m.to_square)
                bad = {"f3", "g4"} if me == chess.WHITE else {"f6", "g5"}
                if dest in bad and f"pawn_{dest}" not in out:
                    out.append(f"pawn_{dest}")
            if piece and piece.piece_type == chess.QUEEN and no < 6 and "early_queen" not in out:
                out.append("early_queen")
            if b.is_castling(m):
                castled = True
            if my_moves == 10 and not castled:
                out.append("not_castled")
        b.push(m)
    return out


def game_metrics(rows: list[dict], game: dict, nodes, start: chess.Board, me: bool, run_key: str) -> dict:
    blunders = [r for r in rows if r["label"] == "blunder"]
    decisive = next((r["ply"] for r in rows if r["cp_before"] >= -100 and r["cp_after"] <= -300), None)
    mid = [r["think_time"] for r in rows if r["phase"] == "middlegame" and r["think_time"] is not None]
    fast = [r for r in blunders if r["think_time"] is not None and r["think_time"] < 5]
    opp_bl = sum(r["opp_blundered"] for r in rows)
    pun = sum(r["punished"] for r in rows)
    flags = {}
    if game.get("result") == "loss" and (game.get("my_clock_end") or 0) > 300:
        flags["lost_with_time"] = round(game["my_clock_end"])
    if mid and sum(1 for t in mid if t < 5) / len(mid) > 0.5:
        flags["rushed_middlegame"] = round(sum(1 for t in mid if t < 5) / len(mid), 2)
    if fast:
        flags["fast_blunders"] = len(fast)
    if opp_bl - pun > 0:
        flags["unpunished"] = opp_bl - pun
    habits = opening_habits(nodes, start, me)
    if habits:
        flags["opening_habits"] = habits
    return {
        "url": game["url"], "run_key": run_key,
        "blunders": len(blunders),
        "mistakes": sum(1 for r in rows if r["label"] == "mistake"),
        "inaccuracies": sum(1 for r in rows if r["label"] == "inaccuracy"),
        "decisive_blunder_ply": decisive,
        "opp_blunders": opp_bl, "punished": pun,
        "missed_mates": sum(1 for r in rows if r["cp_before"] >= 9000 and r["cp_after"] < 9000),
        "avg_think_mid": round(sum(mid) / len(mid), 1) if mid else None,
        "fast_blunders": len(fast),
        "rule_flags": json.dumps(flags, sort_keys=True),
    }
