"""Corner, side, center: the classic opening proverb.

The board is cut into corners, sides and the center by a band along each edge (6 lines on 19x19, 5 on 13x13; 9x9 is
too small for the proverb). An area is open while it holds at most one stone: an empty corner still to take, or a
lone stone still to enclose or approach (an empty-only rule almost never fired: by move 10 every corner has a stone).
A move breaks the order when it goes to the side while a corner is open, or to the center while a corner or side is
open.

A break is only worth pointing out when the better move keeps the order: it is itself in an open area of the kind
that was skipped, and it doesn't touch a stone (a contact move there is about the fight, not the open area).
Otherwise the position asked for something else (an answer to an approach, say) and the proverb would teach the
wrong thing.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

COLS = "ABCDEFGHJKLMNOPQRST"
BAND = {19: 6, 13: 5}
RANK = {"corner": 0, "side": 1, "center": 2}
WHERE = {"corner": "in a corner", "side": "on the side", "center": "in the center"}


def applies(size: int) -> bool:
    return size in BAND


def _rc(v: str | None) -> tuple[int, int] | None:
    """(row, col), both from 0, row 0 = row 1 (as goreport.board and the Kifu-Sensei board)."""
    if not v or v.lower() == "pass":
        return None
    return int(v[1:]) - 1, COLS.index(v[0].upper())


def _gtp(rc: tuple[int, int]) -> str:
    return f"{COLS[rc[1]]}{rc[0] + 1}"


def _bands(i: int, n: int) -> str | None:
    b = BAND[n]
    return "lo" if i < b else "hi" if i >= n - b else None


def area_of(v: str | None, n: int) -> tuple[str, str] | None:
    """('corner' | 'side' | 'center', area id) for a point, None for a pass or a board the proverb skips."""
    rc = _rc(v)
    if rc is None or not applies(n):
        return None
    rb, cb = _bands(rc[0], n), _bands(rc[1], n)
    if rb and cb:
        return "corner", f"corner-{rb}-{cb}"
    if rb:
        return "side", f"side-row-{rb}"
    if cb:
        return "side", f"side-col-{cb}"
    return "center", "center"


def area_points(area: str, n: int) -> list[str]:
    return [_gtp((r, c)) for r in range(n) for c in range(n) if (area_of(_gtp((r, c)), n) or ("", ""))[1] == area]


OPEN_MAX = 1   # an area with at most this many stones is still open


def stones_by_area(occupied: Iterable[tuple[int, int]], n: int) -> Counter:
    return Counter(area_of(_gtp(rc), n)[1] for rc in occupied)


def open_areas(occupied: Iterable[tuple[int, int]], n: int) -> dict[str, set[str]]:
    """{'corner': area ids, 'side': area ids} holding at most OPEN_MAX stones."""
    cnt = stones_by_area(occupied, n)
    out: dict[str, set[str]] = {"corner": set(), "side": set()}
    for rb in ("lo", "hi"):
        for cb in ("lo", "hi"):
            if cnt[f"corner-{rb}-{cb}"] <= OPEN_MAX:
                out["corner"].add(f"corner-{rb}-{cb}")
        for k in ("row", "col"):
            if cnt[f"side-{k}-{rb}"] <= OPEN_MAX:
                out["side"].add(f"side-{k}-{rb}")
    return out


def breaks(kind: str, opened: dict[str, set[str]]) -> str | None:
    """The kind of open area a move of this kind skipped ('corner' before 'side'), or None."""
    if opened["corner"] and kind in ("side", "center"):
        return "corner"
    if opened["side"] and kind == "center":
        return "side"
    return None


def check(occupied: Iterable[tuple[int, int]], n: int, played: str | None, best: str | None) -> dict[str, Any] | None:
    """Where your move and the better move were, whether you broke the order, and whether the better move kept it
    (only then is the break `flagged`). None when the proverb doesn't apply."""
    mine, good = area_of(played, n), area_of(best, n)
    if mine is None:
        return None
    occupied = list(occupied)
    opened = open_areas(occupied, n)
    skipped = breaks(mine[0], opened)
    brc = _rc(best)
    calm = brc is not None and not any((brc[0] + dr, brc[1] + dc) in set(occupied)
                                       for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)))
    # a better move that touches a stone is about the fight there, not about taking the open area
    flagged = bool(skipped and good and good[0] == skipped and good[1] in opened[skipped] and calm)
    best_skipped = breaks(good[0], opened) if good else None
    out = {"mine": mine[0], "best": good[0] if good else None, "broke": skipped is not None,
           "best_broke": None if good is None else best_skipped is not None, "flagged": flagged, "text": None,
           "shade": []}
    if flagged:
        state = "was still empty" if stones_by_area(occupied, n)[good[1]] == 0 else "had only one stone"
        if skipped == "corner":
            out["text"] = f"Corner first: the corner at {best} {state}, and you played {WHERE[mine[0]]}."
        else:
            out["text"] = f"Side before center: the side at {best} {state}, and you played in the center."
        out["shade"] = area_points(good[1], n)   # the area the text names
    return out


def label_line(c: dict[str, Any]) -> str:
    """'Your move was on the side; the better move was in a corner.'"""
    if c["best"] is None or c["best"] == c["mine"]:
        return f"Corner, side, center: you played {WHERE[c['mine']]}" + (", as did the better move." if c["best"] else ".")
    return f"Corner, side, center: you played {WHERE[c['mine']]}; the better move was {WHERE[c['best']]}."
