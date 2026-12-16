"""Checked facts for an explanation written for the actual position.

`coach_facts` gathers, for each of your costliest mistakes, only things the pipeline has verified:
KataGo's best move and line, the opponent's best answer to the move you played (what your move allowed),
stones each line captures, the human-style model's odds at the player's level, and Kifu-Sensei's board findings.
An explanation (data/derived/coach_notes.json) is written from these facts alone, and every coordinate
it names must be drawn on the board (`coords_in` / `check_note`).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .board import COLS, gtp_to_rc, replay

COORD = re.compile(r"\b([A-HJ-T])(1[0-9]|[1-9])\b")


def coords_in(text: str, size: int) -> list[str]:
    out = []
    for c, r in COORD.findall(text):
        v = f"{c}{r}"
        if COLS.index(c) < size and int(r) <= size and v not in out:
            out.append(v)
    return out


def _gtp(r: int, c: int) -> str:
    return f"{COLS[c]}{r + 1}"


def play_line(board, first_color: str, line: list[str], limit: int = 8) -> list[dict[str, Any]]:
    """Play a line on a copy of the board; record each move's colour and any stones it captures."""
    b = board.copy()
    col = first_color.lower()
    out = []
    for mv in line[:limit]:
        rc = gtp_to_rc(mv)
        caps = []
        if rc is not None:
            before = {(r, c): b.get(r, c) for r in range(b.side) for c in range(b.side)}
            try:
                b.play(rc[0], rc[1], col)
            except ValueError:
                break
            caps = sorted(_gtp(r, c) for (r, c), s in before.items() if s and s != col and b.get(r, c) is None)
        out.append({"move": mv, "color": col.upper(), "captures": caps})
        col = "w" if col == "b" else "b"
    return out


def ascii_board(board, size: int) -> str:
    rows = ["   " + " ".join(COLS[:size])]
    for r in range(size - 1, -1, -1):
        rows.append(f"{r+1:>2} " + " ".join({"b": "X", "w": "O"}.get(board.get(r, c), ".") for c in range(size)))
    return "\n".join(rows)


def chains(board, size: int):
    seen, out = set(), []
    for r in range(size):
        for c in range(size):
            col = board.get(r, c)
            if not col or (r, c) in seen:
                continue
            stack, grp, libs = [(r, c)], [], set()
            seen.add((r, c))
            while stack:
                y, x = stack.pop()
                grp.append((y, x))
                for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                    if 0 <= ny < size and 0 <= nx < size:
                        s2 = board.get(ny, nx)
                        if s2 is None:
                            libs.add((ny, nx))
                        elif s2 == col and (ny, nx) not in seen:
                            seen.add((ny, nx))
                            stack.append((ny, nx))
            out.append((col, grp, libs))
    return out


def group_swings(board_before, board_after, size: int, own_before, own_after, min_swing: float = 0.9):
    """Chains whose expected owner changed between before and after your move (KataGo ownership, Black = +1).

    KataGo's ownership array runs from the top row down, so row r (0 = bottom) is index (size-1-r)*size + c.
    """
    if not own_before or not own_after:
        return []
    idx = lambda r, c: (size - 1 - r) * size + c  # noqa: E731
    out = []
    for col, grp, _ in chains(board_after, size):
        if len(grp) < 2:
            continue
        sign = 1 if col == "b" else -1
        b = sum(own_before[idx(r, c)] for r, c in grp) / len(grp) * sign
        a = sum(own_after[idx(r, c)] for r, c in grp) / len(grp) * sign
        if abs(a - b) >= min_swing:
            out.append({"color": col.upper(), "stones": sorted(_gtp(r, c) for r, c in grp), "size": len(grp),
                        "owner_before": round(b, 2), "owner_after": round(a, 2)})
    return sorted(out, key=lambda g: -g["size"] * abs(g["owner_after"] - g["owner_before"]))


def low_liberty_chains(board, size: int, near: list[str], max_libs: int = 2):
    pts = [gtp_to_rc(v) for v in near if v and gtp_to_rc(v)]
    out = []
    for col, grp, libs in chains(board, size):
        if len(libs) <= max_libs and any(max(abs(r - pr), abs(c - pc)) <= 3 for r, c in grp for pr, pc in pts):
            out.append({"color": col.upper(), "stones": sorted(_gtp(r, c) for r, c in grp),
                        "liberties": sorted(_gtp(r, c) for r, c in libs)})
    return out


def coach_facts(rows: list[dict[str, Any]], pats: dict, games_by_id: dict, mistakes: list[dict[str, Any]],
                deep_dir: Path | None = None) -> list[dict[str, Any]]:
    by_key = {(r["game_id"], r["move_number"]): r for r in rows}
    out = []
    for r in mistakes:
        g = games_by_id[r["game_id"]]
        size = g["board_size"]
        board = None
        for k, (b, _) in enumerate(replay(size, g["setup"], g["moves"])):
            if k == r["move_number"] - 1:
                board = b.copy()
                break
        me = r["color"]
        opp = "W" if me == "B" else "B"
        nxt = by_key.get((r["game_id"], r["move_number"] + 1))
        after = board.copy()
        if gtp_to_rc(r["move"]):
            rc = gtp_to_rc(r["move"])
            after.play(rc[0], rc[1], me.lower())
        p = pats.get((r["game_id"], r["move_number"]), {})
        deep = {}
        if deep_dir and (deep_dir / f"{r['game_id']}.json").exists():
            deep = json.loads((deep_dir / f"{r['game_id']}.json").read_text())["turns"]
        ob = (deep.get(str(r["move_number"] - 1)) or {}).get("ownership")
        oa = (deep.get(str(r["move_number"])) or {}).get("ownership")
        near = [r["move"], r["best_move"]] + r["best_pv"][:2]
        sgn = 1 if r["color"] == "B" else -1
        flips = {"became_theirs": [], "became_yours": []}
        if ob and oa:
            for i in range(size * size):
                dlt = (oa[i] - ob[i]) * sgn
                if abs(dlt) > 0.6:
                    v = _gtp(size - 1 - i // size, i % size)
                    flips["became_theirs" if dlt < 0 else "became_yours"].append(v)
        before_info = deep.get(str(r["move_number"] - 1)) or {}
        after_info = deep.get(str(r["move_number"])) or {}
        confirmed = None
        if before_info.get("rootInfo") and after_info.get("rootInfo"):
            confirmed = round(sgn * (before_info["rootInfo"]["scoreLead"] - after_info["rootInfo"]["scoreLead"]), 1)
        cands = [{"move": m["move"], "lead_for_you": round(sgn * m["scoreLead"], 1), "line": m["pv"][:6]}
                 for m in (before_info.get("moveInfos") or [])[:5]]
        keep = lambda fs: [f["detail"] for f in fs if f.get("salience") != "background"]  # noqa: E731
        out.append({
            "game_id": r["game_id"], "move_number": r["move_number"], "size": size, "you": me,
            "date": g["date"], "lead_before_for_you": r["lead_before"], "point_loss": r["point_loss"],
            "phase": r["phase"],
            "your_move": r["move"], "best_move": r["best_move"],
            "best_line": play_line(board, me, r["best_pv"]),
            "punish_line": play_line(after, opp, nxt["best_pv"]) if nxt else [],
            "opponent_actual_reply": nxt["move"] if nxt else None,
            "opponent_reply_loss": nxt["point_loss"] if nxt else None,
            "player_rank": g["me"].get("rank"),
            "human_at_your_level": {"your_move": r.get("human_prob"), "best_move": r.get("best_human_prob")},
            "signals": p.get("signals", []), "best_signals": p.get("best_signals", []),
            "findings_your_move": keep(p.get("findings", [])),
            "findings_best_move": keep(p.get("best_findings", [])),
            "confirmed_loss_200_visits": confirmed,
            "candidates_200_visits": cands,
            "territory_map_flips": flips,
            "groups_that_swung_after_your_move": group_swings(board, after, size, ob, oa),
            "short_of_liberties_before": low_liberty_chains(board, size, near),
            "board": ascii_board(board, size),
        })
        fct = out[-1]
        fct["best_line_purposes"] = line_purposes(g, r["move_number"], me, fct["best_line"])
        fct["punish_line_purposes"] = line_purposes(g, r["move_number"], opp, fct["punish_line"], after_move=r["move"])
        add_move_context(fct, g, by_key.get((r["game_id"], r["move_number"] - 1)))
    return out


OPPONENT_SLIP = 5.0   # points: the opponent's last move lost this much, so the player had something to punish


def add_move_context(fct: dict[str, Any], game: dict[str, Any], previous: dict[str, Any] | None) -> None:
    """What the move played does on the board, the opponent's move just before it (and whether it was a big
    mistake to punish), and where on the board the moves are, in words, so a note never has to guess them."""
    from .claims import describe

    played = play_line(board_from_moves(game, fct["move_number"]), fct["you"], [fct["your_move"]], limit=1)
    p = line_purposes(game, fct["move_number"], fct["you"], played) if played else []
    fct["your_move_purposes"] = p[0]["does"] if p else []
    fct["your_move_captures"] = played[0]["captures"] if played else []
    slip = bool(previous and not previous.get("is_me", False) and previous.get("point_loss", 0) >= OPPONENT_SLIP
                and previous.get("move") and previous["move"].lower() != "pass")
    fct["their_last_move"] = ({"move": previous["move"], "was_a_big_mistake": slip}
                              if previous and previous.get("move") else None)
    size = fct["size"]
    points = [fct["your_move"], fct["best_move"]] + [m["move"] for m in fct["punish_line"][:1]]
    fct["where"] = {v: describe(v, size) for v in points if v and COORD.fullmatch(v)}


def board_from_moves(game: dict[str, Any], move_number: int):
    """The sgfmill board before `move_number`."""
    for k, (b, _) in enumerate(replay(game["board_size"], game["setup"], game["moves"])):
        if k == move_number - 1:
            return b.copy()
    raise ValueError(f"no move {move_number}")


def board_from_ascii(text: str, size: int):
    """The board in a fact's `board` field (X = Black, O = White) as an sgfmill board."""
    from sgfmill import boards
    b = boards.Board(size)
    for line in text.splitlines()[1:]:
        parts = line.split()
        r = int(parts[0]) - 1
        for c, ch in enumerate(parts[1:]):
            if ch in "XO":
                b.play(r, c, "b" if ch == "X" else "w")
    return b


def stones_on_boards(note: dict[str, Any], fact: dict[str, Any]) -> set[str]:
    """Stones a note may point to as a group: stones on the board before the move, your move, the drawn line moves."""
    out = {fact["your_move"]}
    out |= {m["move"] for m in fact["best_line"][:max(1, note.get("best_len", 0))]}
    out |= {m["move"] for m in fact["punish_line"][:note.get("punish_len", 0)]}
    if fact.get("board"):
        b = board_from_ascii(fact["board"], fact["size"])
        out |= {_gtp(r, c) for r in range(fact["size"]) for c in range(fact["size"]) if b.get(r, c)}
    return out


def group_points(fact: dict[str, Any], stones: list[str]) -> list[str]:
    """Every stone of the groups that `stones` belong to (on the board before the move); a stone that isn't on that
    board yet (a numbered move) stands for itself."""
    from .safety import groups
    if not stones:
        return []
    if not fact.get("board"):
        return list(stones)
    b = board_from_ascii(fact["board"], fact["size"])
    out: list[str] = []
    for v in stones:
        rc = gtp_to_rc(v)
        col = b.get(*rc) if rc else None
        if not col:
            out.append(v)
            continue
        g = next((g for g in groups(b, fact["size"], col.upper()) if v in g["stones"]), None)
        out += g["stones"] if g else [v]
    return sorted(set(out))


def check_note(note: dict[str, Any], fact: dict[str, Any]) -> list[str]:
    """Coordinates the note names that the board won't show."""
    shown = {fact["your_move"], fact["best_move"]}
    shown |= set(group_points(fact, note.get("group_stones", [])))
    shown |= {m["move"] for m in fact["best_line"][:note.get("best_len", 0)]}
    shown |= {m["move"] for m in fact["punish_line"][:note.get("punish_len", 0)]}
    shown |= set(note.get("extra_marks", {}))
    if note.get("shade"):
        shown |= set(fact["territory_map_flips"]["became_theirs"]) | set(fact["territory_map_flips"]["became_yours"])
    return [v for v in coords_in(note["text"], fact["size"]) if v not in shown]


NUMBERED = re.compile(r"\b(\d{1,2}) at ([A-HJ-T](?:1[0-9]|[1-9]))\b")


def check_numbers(note: dict[str, Any], fact: dict[str, Any]) -> list[str]:
    """Each "N at X" must be the Nth move of one of the two drawn lines."""
    bad = []
    for num, v in NUMBERED.findall(note["text"]):
        k = int(num) - 1
        ok = any(k < ln and k < len(line) and line[k]["move"] == v
                 for line, ln in ((fact["best_line"], note.get("best_len", 0)), (fact["punish_line"], note.get("punish_len", 0))))
        if not ok:
            bad.append(f"{num} at {v}")
    return bad


def costliest(rows: list[dict[str, Any]], n: int = 20) -> list[dict[str, Any]]:
    """Your biggest point losses while the game was contested, one per (game, best move)."""
    seen, out = set(), []
    pool = [r for r in rows if r["is_me"] and 0.10 <= r["winrate_before"] <= 0.90]
    for r in sorted(pool, key=lambda r: r["point_loss"], reverse=True):
        k = (r["game_id"], r["best_move"])
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
        if len(out) == n:
            break
    return out


# ---------- what each move of a drawn line does ----------------------------------------

def ks_board_before(game: dict[str, Any], move_number: int):
    """Kifu-Sensei board for the position before `move_number`."""
    from .kifusensei.board import PASS, Board, Color, point_from_go_notation

    size = game["board_size"]
    b = Board(size).place_setup_stones(
        black=[point_from_go_notation(v, size) for v in game["setup"]["B"]],
        white=[point_from_go_notation(v, size) for v in game["setup"]["W"]])
    for m in game["moves"][:move_number - 1]:
        mv = PASS if not m["gtp"] or m["gtp"].lower() == "pass" else point_from_go_notation(m["gtp"], size)
        b = b.place_move(mv, Color.from_letter(m["color"])).board
    return b


def _try(board, point, color):
    from .kifusensei.board import BoardError
    try:
        return board.place_move(point, color)
    except BoardError:
        return None


def protected_cuts(before, after, p, color) -> list[str]:
    """Cutting points near `p` that the opponent could play before the move, but where a stone would now be in atari
    (or can't be played at all): the move protects them without filling them."""
    from .kifusensei.board import Point, point_to_go_notation

    size = before.size
    out = []
    for dr in (-2, -1, 0, 1, 2):
        for dc in (-2, -1, 0, 1, 2):
            if abs(dr) + abs(dc) > 2 or (dr, dc) == (0, 0):
                continue
            q = Point(p.row + dr, p.col + dc)
            if not after.is_on_board(q) or not after.is_empty(q):
                continue
            own = {after.chain_at(n) for n in after.neighbors(q) if after.get(n) == color}
            own_before = {before.chain_at(n) for n in before.neighbors(q) if before.get(n) == color}
            if len(own) < 2 or len(own_before) < 2:
                continue
            was = _try(before, q, color.opponent)
            now = _try(after, q, color.opponent)
            if was is None or was.is_capture or (was.liberty_count or 0) < 2:
                continue
            if now is None or (not now.is_capture and (now.liberty_count or 0) <= 1):
                out.append(point_to_go_notation(q, size))
    return out


def line_purposes(game: dict[str, Any], move_number: int, first_color: str, line: list[dict[str, Any]],
                  after_move: str | None = None) -> list[dict[str, Any]]:
    """For each move of a drawn line, the board facts Kifu-Sensei can verify: atari, capture, connection,
    extension, liberties, plus the cutting points it protects. `after_move` is played first (the player's move,
    for the right-hand board)."""
    from .kifusensei.board import BoardError, Color, point_from_go_notation, point_to_go_notation
    from .kifusensei.concepts import context_for_move, run_detectors

    size = game["board_size"]
    board = ks_board_before(game, move_number)
    color = Color.from_letter(first_color)
    if after_move:
        from .kifusensei.board import PASS
        mv = PASS if after_move.lower() == "pass" else point_from_go_notation(after_move, size)
        res = _try(board, mv, color.opponent)
        if res is None:
            return []
        board = res.board
    out = []
    for i, m in enumerate(line):
        if not m["move"] or m["move"].lower() == "pass":
            out.append({"n": i + 1, "move": "pass", "does": ["passes: nothing urgent is left here"]})
            color = color.opponent
            continue
        p = point_from_go_notation(m["move"], size)
        try:
            ctx = context_for_move(board, p, move_number=move_number + i, color=color)
        except BoardError:
            break
        does = [f.detail for f in run_detectors(ctx)
                if f.salience.name.lower() != "background" and f.concept not in ("tenuki", "line_number", "board_zone")]
        cuts = protected_cuts(board, ctx.board_after, p, color)
        if cuts:
            does.append(f"protects the cutting point{'s' if len(cuts) > 1 else ''} at {', '.join(cuts)}: "
                        f"a {'White' if color.value == 'b' else 'Black'} stone there would be in atari")
        out.append({"n": i + 1, "move": m["move"], "color": color.value.upper(), "does": does})
        board = ctx.board_after
        color = color.opponent
    return out
