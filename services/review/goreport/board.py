"""Board replay: the stones on the board after each move, captures removed."""

from __future__ import annotations

from typing import Any

from sgfmill import boards

COLS = "ABCDEFGHJKLMNOPQRST"
FAR = 5   # Chebyshev distance from the opponent's last move that counts as playing elsewhere (as Kifu-Sensei's tenuki)


def gtp_to_rc(v: str) -> tuple[int, int] | None:
    if v.lower() == "pass":
        return None
    return int(v[1:]) - 1, COLS.index(v[0].upper())


def _xy(v: str | None) -> tuple[int, int] | None:
    """GTP vertex -> (column index, row number), or None for a pass."""
    if not v or v.lower() == "pass":
        return None
    return COLS.index(v[0].upper()), int(v[1:])


def _dist(a: str | None, b: str | None) -> int | None:
    """Chebyshev distance between two GTP vertices, or None if either is a pass."""
    pa, pb = _xy(a), _xy(b)
    if not pa or not pb:
        return None
    return max(abs(pa[0] - pb[0]), abs(pa[1] - pb[1]))


def replay(size: int, setup: dict[str, list[str]], moves: list[dict[str, Any]]):
    """Yield (board, to_play) for positions 0..N."""
    board = boards.Board(size)
    for color in ("B", "W"):
        for v in setup.get(color, []):
            rc = gtp_to_rc(v)
            board.play(rc[0], rc[1], color.lower())
    first = moves[0]["color"] if moves else ("W" if setup.get("B") and not setup.get("W") else "B")
    yield board, first
    for i, m in enumerate(moves):
        rc = gtp_to_rc(m["gtp"])
        if rc is not None:
            try:
                board.play(rc[0], rc[1], m["color"].lower())
            except ValueError:
                pass  # illegal/occupied point in a hand-recorded game: keep going
        nxt = moves[i + 1]["color"] if i + 1 < len(moves) else ("W" if m["color"] == "B" else "B")
        yield board, nxt
