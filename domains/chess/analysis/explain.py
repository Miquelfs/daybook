"""Ported from ~/Desktop/chess/explain.py (the reference implementation).

Plain-language, engine-free facts about why a move is good or bad, each with board shapes.

Everything is computed with python-chess from the actual position and the engine lines (no
guessing): captures, checks, forks, hanging pieces, ignored threats, mate threats, and the
material balance at the end of a line. Each fact is {"t": text, "shapes": [chessground shapes]}
so the trainer can draw it: arrows {orig, dest, brush} and circles {orig, brush}.
"""
import chess

VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}
NAME = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook",
        chess.QUEEN: "queen", chess.KING: "king"}


def sq(s):
    return chess.square_name(s)


def piece_str(p, s):
    return f"{NAME[p.piece_type]} on {sq(s)}"


def arrow(a, b, brush):
    return {"orig": sq(a), "dest": sq(b), "brush": brush}


def circle(a, brush):
    return {"orig": sq(a), "brush": brush}


def fact(text, *shapes):
    return {"t": text, "shapes": list(shapes)}


def material(board, color):
    def side(c):
        return sum(VAL[p.piece_type] for p in board.piece_map().values() if p.color == c and p.piece_type != chess.KING)
    return side(color) - side(not color)


def cheapest_attacker(board, color, s):
    att = board.attackers(color, s)
    return min(att, key=lambda a: VAL[board.piece_at(a).piece_type]) if att else None


def en_prise(board, color):
    """Pieces of `color` the other side can win: attacked and undefended, or attacked by a cheaper piece."""
    out = {}
    for s, p in board.piece_map().items():
        if p.color != color or p.piece_type == chess.KING:
            continue
        a = cheapest_attacker(board, not color, s)
        if a is None:
            continue
        if not board.attackers(color, s) or VAL[board.piece_at(a).piece_type] < VAL[p.piece_type]:
            out[s] = (p, a)
    return out


def mate_in_one(board):
    for m in board.legal_moves:
        board.push(m)
        mate = board.is_checkmate()
        board.pop()
        if mate:
            return m
    return None


def parse_line(board, moves):
    """moves: list of UCI strings, or one SAN string ('Qxf4 Nb5 c5'). Stops at the first illegal move."""
    b, out = board.copy(), []
    items = moves.split() if isinstance(moves, str) else list(moves)
    for t in items:
        try:
            m = b.parse_san(t) if isinstance(moves, str) else chess.Move.from_uci(t)
        except ValueError:
            break
        if m not in b.legal_moves:
            break
        out.append(m)
        b.push(m)
    return out


def line_outcome(board, line, me):
    """Material result of a line, measured at the last quiet point (never in the middle of an exchange)."""
    b = board.copy()
    start = material(b, me)
    quiet_d, quiet_n = 0, 0
    for i, m in enumerate(line):
        b.push(m)
        if b.is_checkmate():
            return "it ends in checkmate for you" if b.turn != me else "it ends in checkmate against you"
        nxt = line[i + 1] if i + 1 < len(line) else None
        # quiet = no capture just played that could be recaptured next, and no check pending
        if not b.is_check() and (nxt is None and not board_is_capture_last(b) or nxt is not None and not b.is_capture(nxt)):
            quiet_d, quiet_n = material(b, me) - start, i + 1
    if quiet_n == 0 or quiet_d == 0:
        return None
    d, n = quiet_d, (quiet_n + 1) // 2
    what = {1: "a pawn", 2: "the exchange (rook for a minor piece)", 3: "a piece", 4: "a piece and a pawn",
            5: "a rook", 6: "a rook and a pawn", 8: "a rook and a piece", 9: "the queen"}.get(abs(d), f"{abs(d)} points of material")
    return f"you {'win' if d > 0 else 'lose'} {what} ({'+' if d > 0 else '−'}{abs(d)}) within {n} move{'s' if n > 1 else ''}"


def board_is_capture_last(b):
    """Was the last move a capture (so a recapture might follow beyond the line)?"""
    m = b.pop()
    cap = b.is_capture(m)
    b.push(m)
    return cap


def move_facts(board, move, me, is_best):
    """Facts about one of MY moves from `board` (me to move). Brushes: green = good for me, red = bad for me,
    blue = what my move attacks, yellow = threats."""
    facts = []
    good, bad = ("green", "red")
    san = board.san(move)
    mover = board.piece_at(move.from_square)
    before_mine = en_prise(board, me)
    captured = board.piece_at(move.to_square) or (chess.Piece(chess.PAWN, not me) if board.is_en_passant(move) else None)
    after = board.copy()
    after.push(move)
    move_arrow = arrow(move.from_square, move.to_square, good if is_best else bad)

    if captured:
        facts.append(fact(f"{san} takes the {NAME[captured.piece_type]} on {sq(move.to_square)}.", move_arrow))
    if after.is_checkmate():
        facts.append(fact("It's checkmate.", move_arrow))
        return facts
    if after.is_check():
        facts.append(fact(f"{san} is check, so they have no time for their own plans.", move_arrow,
                          circle(after.king(not me), "yellow")))

    # fork: the moved piece attacks 2+ targets worth attacking
    targets = []
    for s in after.attacks(move.to_square):
        p = after.piece_at(s)
        if p and p.color != me and (p.piece_type == chess.KING or VAL[p.piece_type] > VAL[mover.piece_type]
                                    or not after.attackers(not me, s)):
            targets.append(s)
    if len(targets) >= 2:
        facts.append(fact(
            f"The {NAME[mover.piece_type]} on {sq(move.to_square)} attacks the "
            f"{' and the '.join(piece_str(after.piece_at(s), s) for s in targets)} at once: a fork.",
            *[arrow(move.to_square, s, "blue") for s in targets]))
    else:
        # simple new attack on something valuable or loose
        for s in targets[:1]:
            p = after.piece_at(s)
            if p.piece_type != chess.KING:
                facts.append(fact(f"It attacks the {piece_str(p, s)}.", arrow(move.to_square, s, "blue")))

    if not after.is_check():
        b2 = after.copy()
        b2.push(chess.Move.null())
        threat = mate_in_one(b2)
        if threat:
            facts.append(fact(f"It threatens {b2.san(threat)}, checkmate.", arrow(threat.from_square, threat.to_square, "yellow")))

    # my own pieces: threats handled, ignored, created
    after_mine = en_prise(after, me)
    for s, (p, a) in before_mine.items():
        if s == move.from_square:
            if move.to_square not in after_mine:
                facts.append(fact(f"It takes the attacked {NAME[p.piece_type]} out of danger.", move_arrow))
            continue
        if s not in after_mine:
            facts.append(fact(f"It deals with the threat to your {piece_str(p, s)}.", circle(s, good)))
        else:
            na = after_mine[s][1]
            facts.append(fact(f"It ignores the threat to your {piece_str(p, s)}: the {NAME[after.piece_at(na).piece_type]} "
                              f"on {sq(na)} can still take it.", circle(s, bad), arrow(na, s, bad)))
    for s, (p, a) in after_mine.items():
        if s in before_mine or (s == move.from_square):
            continue
        if s == move.to_square:
            if is_best:
                facts.append(fact(f"The {NAME[p.piece_type]} on {sq(s)} can be taken, but that's the point: "
                                  f"taking it costs them more (see the line).", circle(s, "yellow"), arrow(a, s, "yellow")))
            else:
                facts.append(fact(f"The {NAME[p.piece_type]} on {sq(s)} can simply be taken by the "
                                  f"{NAME[after.piece_at(a).piece_type]} on {sq(a)}.", circle(s, bad), arrow(a, s, bad)))
        else:
            facts.append(fact(f"It leaves your {piece_str(p, s)} hanging: the {NAME[after.piece_at(a).piece_type]} "
                              f"on {sq(a)} can take it.", circle(s, bad), arrow(a, s, bad)))

    if not after.is_game_over():
        their_mate = mate_in_one(after)
        if their_mate:
            facts.append(fact(f"It allows {after.san(their_mate)}, checkmate.",
                              arrow(their_mate.from_square, their_mate.to_square, bad)))
    return facts


def _reply_targets(after, r, me):
    """My pieces the opponent's reply attacks that are worth mentioning (king, more valuable, or loose)."""
    b = after.copy()
    mover = b.piece_at(r.from_square)
    b.push(r)
    out = []
    for s in b.attacks(r.to_square):
        p = b.piece_at(s)
        if p and p.color == me and (p.piece_type == chess.KING or VAL[p.piece_type] > VAL[mover.piece_type]
                                    or not b.attackers(me, s)):
            out.append(s)
    return b, mover, out


def reply_detail(after, r, me):
    cap = after.piece_at(r.to_square)
    b, mover, targets = _reply_targets(after, r, me)
    bits = []
    if cap:
        bits.append(f"taking your {NAME[cap.piece_type]}")
    if b.is_checkmate():
        bits.append("checkmate")
    elif len(targets) >= 2:
        bits.append("attacking your " + " and your ".join(piece_str(b.piece_at(s), s) for s in targets)
                    + " at once (a fork)")
    elif b.is_check():
        bits.append("with check")
    elif targets:
        bits.append(f"attacking your {piece_str(b.piece_at(targets[0]), targets[0])}")
    return (", " + ", ".join(bits)) if bits else ""


def reply_shapes(after, r, me):
    b, mover, targets = _reply_targets(after, r, me)
    return [arrow(r.from_square, r.to_square, "red")] + [arrow(r.to_square, s, "red") for s in targets if len(targets) >= 2]


def why(fen, uci, line_after=None, is_best=False):
    """Facts for MY move `uci` in `fen`. line_after: engine line after the move (UCI list or SAN string):
    for the best move its continuation, for a bad move the opponent's refutation."""
    board = chess.Board(fen)
    me = board.turn
    move = chess.Move.from_uci(uci)
    if move not in board.legal_moves:
        return []
    facts = move_facts(board, move, me, is_best)
    after = board.copy()
    after.push(move)
    cont = parse_line(after, line_after) if line_after else []
    if cont and not is_best:
        r = cont[0]
        facts.append(fact(f"Their best answer is {after.san(r)}{reply_detail(after, r, me)}.",
                          *reply_shapes(after, r, me)))
    out = line_outcome(board, [move] + cont, me) if cont else None
    if out and not is_best and " win " in f" {out} ":
        out = None          # "your bad move wins material" confuses more than it helps
    if out and is_best and " lose " in f" {out} ":
        facts.append(fact(f"Following the engine line, {out.replace('you lose', 'you give up')}, "
                          "but you keep the better position: activity and safety matter more here."))
    elif out:
        facts.append(fact(f"Following the engine line, {out}."))
    return facts


def missed_chances(fen):
    """What the opponent had left en prise before my move."""
    board = chess.Board(fen)
    me = board.turn
    out = []
    for s, (p, a) in en_prise(board, not me).items():
        out.append(fact(f"Their {piece_str(p, s)} could be won: your {NAME[board.piece_at(a).piece_type]} on {sq(a)} attacks it.",
                        circle(s, "green"), arrow(a, s, "green")))
    threats = [fact(f"Their {NAME[board.piece_at(a).piece_type]} on {sq(a)} is attacking your {piece_str(p, s)}.",
                    circle(s, "red"), arrow(a, s, "red"))
               for s, (p, a) in en_prise(board, me).items()]
    return out, threats


def puzzle_explanation(fen, played_san, solution_ucis, refutation_san):
    """{'position': [...], 'best': [...], 'played': [...]} facts for the trainer and game reviews."""
    board = chess.Board(fen)
    chances, threats = missed_chances(fen)
    res = {"position": threats + chances, "best": [], "played": []}
    if solution_ucis:
        res["best"] = why(fen, solution_ucis[0], solution_ucis[1:], is_best=True)
    try:
        played = board.parse_san(played_san).uci()
        res["played"] = why(fen, played, refutation_san, is_best=False)
    except ValueError:
        pass
    return res
