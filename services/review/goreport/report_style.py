"""'Your playing style' on the report card.

Most dimensions compare your moves with the better move (KataGo's choice) in the same positions, never with
opponents: your dot is what you do, the green ring is what the positions asked for.

  elsewhere  Answer back or play elsewhere: is your move 5+ lines from the opponent's last move? (19x19, after the opening)
  open       Small or big: is your move in an open area (few stones around it)? (before the endgame)
  sente      Gote or sente: does the opponent's best reply come back next to your move? (`keeps_sente`, reusable)
  fighting   Calm or fighting: does your move touch an opponent stone? (after the opening)
  risky      Safe or risky: does your move leave a new cutting point in your own stones nearby?
  fast       Solid or fast: does a developing move jump away from your own stones instead of staying next to them?
  order      Corner, side, center (the opening proverb, proverb.py): does your move skip a corner or side that still has
             room (at most one stone) for a smaller area? (13x13 and 19x19 opening)
  height     Low or high: 3rd line and below, or 4th line and above? (19x19 opening)

Two describe your mistakes rather than your moves, so they have no better-move ring:
  swingy     Steady or swingy: how much of what you lose on undecided moves comes from single big collapses (10+ points).
  phases     Early or late: which phase costs you most per move.
"""

from __future__ import annotations

import html
from typing import Any, Callable

from .proverb import applies, check
from .kifusensei.board import PASS, Board, BoardError, Color, Point, point_from_go_notation

FAR = 5            # Chebyshev distance from the opponent's last move that counts as playing elsewhere (as Kifu-Sensei's tenuki)
SENTE_NEAR = 4     # the opponent's best reply this close to your move means you kept sente (as Kifu-Sensei's sente/gote)
OPEN_RADIUS = 3    # a move is in an open area when the 7x7 box around it holds ...
OPEN_MAX = 3       # ... at most this many stones
COSTLY = 2.0       # points lost for an example to be worth showing
COLLAPSE = 10.0    # a single move losing this much is a collapse
EXAMPLE_NEAR = 4   # an example shows both styles in one spot when your move and the better move are this close
CLOSE = 0.06       # within this share of the better move, call the dimension balanced

COLS = "ABCDEFGHJKLMNOPQRST"


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))


def _xy(v: str | None) -> tuple[int, int] | None:
    if not v or v.lower() == "pass":
        return None
    return COLS.index(v[0].upper()), int(v[1:])


def _dist(a: str | None, b: str | None) -> int | None:
    pa, pb = _xy(a), _xy(b)
    if not pa or not pb:
        return None
    return max(abs(pa[0] - pb[0]), abs(pa[1] - pb[1]))


def _line(v: str | None, n: int) -> int | None:
    p = _xy(v)
    if not p:
        return None
    x, y = p
    return min(x + 1, n - x, y, n + 1 - y)


def keeps_sente(move: str | None, reply: str | None) -> bool | None:
    """Rough sente test: the opponent's best reply (KataGo's) is within SENTE_NEAR lines of the move.
    None when either is a pass or missing."""
    d = _dist(move, reply)
    return None if d is None else d <= SENTE_NEAR


# ---------- board checks (Kifu-Sensei board) ------------------------------------------------------------

def _pt(board: Board, v: str | None) -> Point | None:
    if not v or v.lower() == "pass":
        return None
    p = point_from_go_notation(v, board.size)
    return p if board.is_empty(p) else None


def _play(board: Board, p: Point, color: Color) -> Board | None:
    try:
        return board.place_move(p, color).board
    except BoardError:
        return None


def _touches(board: Board, p: Point | None, color: Color) -> bool | None:
    if p is None:
        return None
    return any(board.get(q) == color.opponent for q in board.neighbors(p))


def _open(board: Board, p: Point | None) -> bool | None:
    if p is None:
        return None
    n, r = board.size, OPEN_RADIUS
    stones = sum(1 for dr in range(-r, r + 1) for dc in range(-r, r + 1)
                 if 0 <= p.row + dr < n and 0 <= p.col + dc < n and board.get(Point(p.row + dr, p.col + dc)) is not None)
    return stones <= OPEN_MAX


def _fast(board: Board, p: Point | None, color: Color) -> bool | None:
    """Developing moves only (not touching the opponent, an own stone within 4 lines): True when no own stone is
    next to it, diagonals included."""
    if p is None or _touches(board, p, color):
        return None
    n = board.size
    near = None
    for dr in range(-4, 5):
        for dc in range(-4, 5):
            q = Point(p.row + dr, p.col + dc)
            if (dr or dc) and 0 <= q.row < n and 0 <= q.col < n and board.get(q) == color:
                d = max(abs(dr), abs(dc))
                near = d if near is None else min(near, d)
    return None if near is None else near >= 2


def _cutting_points(board: Board, p: Point, color: Color) -> set[Point]:
    """Empty points within 2 lines of `p` that touch two or more of `color`'s chains and where an opponent stone
    would not be captured straight away."""
    out = set()
    n = board.size
    for dr in range(-2, 3):
        for dc in range(-2, 3):
            q = Point(p.row + dr, p.col + dc)
            if not (0 <= q.row < n and 0 <= q.col < n) or not board.is_empty(q):
                continue
            chains = {board.chain_at(x) for x in board.neighbors(q) if board.get(x) == color}
            if len(chains) < 2:
                continue
            try:
                res = board.place_move(q, color.opponent)
            except BoardError:
                continue
            if res.is_capture or (res.liberty_count or 0) >= 2:
                out.add(q)
    return out


def _risky(board: Board, p: Point | None, color: Color) -> bool | None:
    """True when the move leaves a cutting point in your own stones nearby that wasn't there before."""
    if p is None:
        return None
    after = _play(board, p, color)
    if after is None:
        return None
    return bool(_cutting_points(after, p, color) - _cutting_points(board, p, color))


# ---------- per-move facts ------------------------------------------------------------------------------

def style_moves(rows: list[dict[str, Any]], games_by_id: dict[str, Any],
                contested: Callable[[list[dict[str, Any]]], list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """All your moves with what each did and what the better move would have done. Style is a habit, so decided
    games count too (most 22k middlegames are decided early); `contested` only marks the moves preferred as examples."""
    by_key = {(r["game_id"], r["move_number"]): r for r in rows}
    mine = [r for r in rows if r["is_me"]]
    live = {(r["game_id"], r["move_number"]) for r in contested(mine)}
    by_game: dict[str, dict[int, dict[str, Any]]] = {}
    for r in mine:
        by_game.setdefault(r["game_id"], {})[r["move_number"]] = r
    out = []
    for gid, want in by_game.items():
        g = games_by_id.get(gid)
        if not g:
            continue
        n = g["board_size"]
        try:
            board = Board(n).place_setup_stones(black=[point_from_go_notation(v, n) for v in g["setup"]["B"]],
                                                white=[point_from_go_notation(v, n) for v in g["setup"]["W"]])
        except BoardError:
            continue
        top = max(want)
        for gm in g["moves"]:
            k = gm["move_number"]
            if k > top:
                break
            r = want.get(k)
            if r:
                color = Color.from_letter(r["color"])
                best = r["move"] if r["is_best"] else r["best_move"]
                last = (by_key.get((gid, k - 1)) or {}).get("move")
                nxt = by_key.get((gid, k + 1))
                reply = None if not nxt else (nxt["move"] if nxt["is_best"] else nxt["best_move"])
                best_reply = reply if r["is_best"] else (r["best_pv"][1] if len(r["best_pv"]) > 1 else None)
                me, bp = _pt(board, r["move"]), _pt(board, best)
                fd, bd = _dist(r["move"], last), _dist(best, last)
                lm, lb = _line(r["move"], n), _line(best, n)
                out.append({
                    **r,
                    "contested": (gid, k) in live,
                    "last": last,
                    "elsewhere": None if fd is None else fd >= FAR, "best_elsewhere": None if bd is None else bd >= FAR,
                    "open": _open(board, me), "best_open": _open(board, bp),
                    "sente": keeps_sente(r["move"], reply), "best_sente": keeps_sente(best, best_reply),
                    "fighting": _touches(board, me, color), "best_fighting": _touches(board, bp, color),
                    "risky": _risky(board, me, color), "best_risky": _risky(board, bp, color),
                    "fast": _fast(board, me, color), "best_fast": _fast(board, bp, color),
                    "height": None if lm is None else lm >= 4, "best_height": None if lb is None else lb >= 4,
                    **_order(board, r, best),
                })
            mv = PASS if not gm["gtp"] or gm["gtp"].lower() == "pass" else point_from_go_notation(gm["gtp"], n)
            try:
                board = board.place_move(mv, Color.from_letter(gm["color"])).board
            except BoardError:
                pass  # illegal point in a hand-recorded game: keep the board as it was
    return out


def _order(board: Board, r: dict[str, Any], best: str | None) -> dict[str, Any]:
    """Corner, side, center (proverb.py) for opening moves on 13x13 and 19x19: did you, and did the better move,
    leave an open corner or side for a smaller area? `order_flag`: you did and the better move took it."""
    n = board.size
    c = check([(p.row, p.col) for p, _ in board.stones()], n, r["move"], best) \
        if r["phase"] == "opening" and applies(n) else None
    if not c or c["best_broke"] is None:
        return {"order": None, "best_order": None, "order_flag": False, "order_shade": [], "order_text": None}
    return {"order": c["broke"], "best_order": c["best_broke"], "order_flag": c["flagged"], "order_shade": c["shade"],
            "order_text": c["text"]}


# ---------- dimensions ----------------------------------------------------------------------------------

# key, left label, right label, which moves count, sentence when you lean left / right of the better move
DIMS: list[tuple[str, str, str, Callable[[dict[str, Any]], bool], str, str]] = [
    ("fighting", "Calm", "Fighting", lambda m: m["phase"] != "opening",
     "You play calmer than the position asks: the better move often touched your opponent's stones.",
     "You fight more than the position asks: the better move often stayed back."),
    ("risky", "Safe", "Risky", lambda m: True,
     "You connect up more carefully than you need to.",
     "Your moves often leave a cutting point in your own stones that the better move didn't. Check for cuts after "
     "each move."),
    ("fast", "Solid", "Fast", lambda m: True,
     "When you build out from your stones you stay close, where a bigger jump was better.",
     "When you build out from your stones you jump further than the position allows. Stay closer when the area is "
     "contested."),
    ("height", "Low (3rd line)", "High (4th line+)", lambda m: m["phase"] == "opening" and m["board_size"] == 19,
     "In the opening you play lower than the better moves, taking corners and sides.",
     "In the opening you play higher than the better moves, aiming at the centre."),
]


# What the two ends of each slider mean, in plain words. Both ends are fine ways to play.
DESC = {
    "fighting": "A calm move keeps a little distance from your opponent's stones. A fighting move touches them and "
                "starts contact. Neither is better in itself: it depends on who is stronger nearby.",
    "risky": "A safe move keeps your stones connected. A risky move reaches further and leaves a cutting point behind. "
             "The risk pays off when your opponent can't use the cut.",
    "fast": "A solid move stays right next to your own stones. A fast move jumps ahead to cover more ground. Solid is "
            "strong but slow; fast covers more but is thinner.",
    "height": "In the opening, a stone on the third line takes territory along the edge. A stone on the fourth line "
              "or higher builds toward the center. Good openings mix the two.",
}


def _how_often(you: float, left: str, right: str) -> str:
    """Where you sit on the slider, in words."""
    side, v = (right, you) if you >= 0.5 else (left, 1 - you)
    return (f"You almost always play {side}." if v >= 0.85 else f"You mostly play {side}." if v >= 0.65 else
            f"You play {left} and {right} about equally often.")


def _share(ms: list[dict[str, Any]], key: str) -> float | None:
    vals = [m[key] for m in ms if m[key] is not None]
    return sum(vals) / len(vals) if vals else None


def _example_rank(m: dict[str, Any]) -> tuple:
    """Prefer an everyday case over a blunder: undecided game, middlegame, a few points lost rather than a collapse."""
    return (m["contested"], m["phase"] == "middlegame", m["point_loss"] <= 10, m["point_loss"])


def dimensions(ms: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each dimension: your share and the better move's share of the right-hand side, plus the best example where
    you leaned your usual way and the better move went the other."""
    dims, used = [], set()
    for key, left, right, keep, s_left, s_right in DIMS:
        pool = [m for m in ms if keep(m) and m[key] is not None and m["best_" + key] is not None]
        y, b = _share(pool, key), _share(pool, "best_" + key)
        if y is None or b is None or len(pool) < 30:
            continue
        lean_right = y > b
        # An example for every slider when there is one: your usual side where the better move was the other side,
        # and the two moves close together so the board shows both styles in the same spot. A different position
        # for each slider. Falls back to the side you lean to, then to moves further apart.
        usual = y >= 0.5
        cands = [m for m in pool if m[key] != m["best_" + key] and m["point_loss"] >= COSTLY
                 and (m["game_id"], m["move_number"]) not in used]
        near = [m for m in cands if (_dist(m["move"], m["best_move"]) or 99) <= EXAMPLE_NEAR]
        ex = next((e for e in ([m for m in near if m[key] == usual], [m for m in near if m[key] == lean_right],
                               [m for m in cands if m[key] == usual], [m for m in cands if m[key] == lean_right]) if e), [])
        pick = max(ex, key=_example_rank) if ex else None
        if pick:
            used.add((pick["game_id"], pick["move_number"]))
        dims.append({"key": key, "left": left, "right": right, "you": y, "best": b, "n": len(pool),
                     "lean_right": lean_right, "sentence": s_right if lean_right else s_left,
                     "balanced": abs(y - b) < CLOSE,
                     "example": pick})
    return dims


def mistake_shape(rows: list[dict[str, Any]], contested) -> dict[str, Any] | None:
    """Steady or swingy (share of points lost on undecided moves that came from collapses), and average loss per
    move in each phase."""
    mine = [r for r in rows if r["is_me"]]
    live = contested(mine)
    lost = sum(r["point_loss"] for r in live)
    if not live or lost <= 0:
        return None
    swing = sum(r["point_loss"] for r in live if r["point_loss"] >= COLLAPSE) / lost
    phases = {}
    for ph in ("opening", "middlegame", "endgame"):
        rs = [r["point_loss"] for r in mine if r["phase"] == ph]
        if rs:
            phases[ph] = sum(rs) / len(rs)
    return {"swing": swing, "phases": phases}


# ---------- drawing -------------------------------------------------------------------------------------

def slider(left: str, right: str, you: float, best: float | None = None) -> str:
    W, H, L, R = 520, 54, 12, 12
    x = lambda v: L + v * (W - L - R)  # noqa: E731
    ring = (f'<circle cx="{x(best):.1f}" cy="24" r="9" fill="none" stroke="#0aac23" stroke-width="3">'
            f'<title>The better move</title></circle>') if best is not None else ""
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" style="max-width:{W}px" role="img" '
            f'aria-label="{_e(left)} to {_e(right)}">'
            f'<line x1="{L}" x2="{W-R}" y1="24" y2="24" stroke="var(--grid)" stroke-width="6" stroke-linecap="round"/>'
            f'{ring}<circle cx="{x(you):.1f}" cy="24" r="8" fill="var(--series-1)"><title>You</title></circle>'
            f'<text x="{L}" y="50">{_e(left)}</text>'
            f'<text x="{W-R}" y="50" text-anchor="end">{_e(right)}</text></svg>')


PHASE_WORD = {"opening": "the opening", "middlegame": "the middle game", "endgame": "the endgame"}


def _short(label: str) -> str:
    return label.split(" (")[0].split(",")[0]


def build_style_section(dims: list[dict[str, Any]], games_by_id: dict[str, Any], board_svg) -> str:
    from .game_report import page_name

    if not dims:
        return ""
    H = ["<h2>Your playing style</h2><p class='note'>Blue dot: what you play. Green ring: what the better move does in "
         "the same positions.</p>"]
    leans = sorted((d for d in dims if not d["balanced"]), key=lambda d: -abs(d["you"] - d["best"]))
    if leans:
        H.append("<p class='lead'>Where you differ most from the better moves: <b>"
                 + ", ".join(_e(_short(d["right"] if d["lean_right"] else d["left"]).lower()) for d in leans[:3])
                 + "</b>.</p>")
    for d in sorted(dims, key=lambda d: (d["balanced"], -abs(d["you"] - d["best"]))):
        H.append(f"<div class='card' id='style-{d['key']}'>")
        title = f"{_short(d['left'])} or {_short(d['right']).lower()}"
        H.append(f"<h3>{_e(title)}</h3>{slider(d['left'], d['right'], d['you'], d['best'])}")
        left, right = _short(d["left"]).lower(), _short(d["right"]).lower()
        H.append(f"<p class='note'>{_e(DESC.get(d['key'], ''))}</p>")
        H.append(f"<p>{_e(_how_often(d['you'], left, right))}" + ("" if d["balanced"] else f" {_e(d['sentence'])}") + "</p>")
        m = d["example"]
        g = games_by_id.get(m["game_id"]) if m else None
        if g:
            opp = g["players"]["W" if g["me"]["color"] == "B" else "B"]["name"]
            svg = board_svg(g, m["move_number"], m["move"], m["best_move"], m["best_pv"])
            yours, better = (right, left) if m[d["key"]] else (left, right)
            H.append("<div style='display:flex;gap:16px;flex-wrap:wrap;align-items:flex-start'>")
            H.append(f"<div style='flex:none;width:300px'>{svg}</div>")
            H.append(f"<p style='flex:1;min-width:200px'>Example: <a href='games/{_e(page_name(g))}'>{_e(g['date'])} vs "
                     f"{_e(opp)}</a>, move {m['move_number']}. You played {_e(m['move'])} (red ✕), the {_e(yours)} "
                     f"choice. Here the {_e(better)} move {_e(m['best_move'])} (green ring) was better.</p></div>")
        H.append("</div>")
    return "".join(H)
