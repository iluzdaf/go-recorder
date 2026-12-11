"""Board replay and position keys.

Each position gets two keys:
  exact      sha1 of (size, stones, side to move), 16 hex chars
  canonical  the same, minimised over the 8 board symmetries, so a joseki seen in
             any corner (or mirrored) matches. Use this to join commentary to positions.
"""

from __future__ import annotations

import hashlib
from typing import Any

from sgfmill import boards

COLS = "ABCDEFGHJKLMNOPQRST"


def gtp_to_rc(v: str) -> tuple[int, int] | None:
    if v.lower() == "pass":
        return None
    return int(v[1:]) - 1, COLS.index(v[0].upper())


def _grid(board: boards.Board, size: int) -> list[list[str]]:
    return [[(board.get(r, c) or ".")[0] for c in range(size)] for r in range(size)]


def _symmetries(g: list[list[str]]):
    n = len(g)
    for k in range(4):
        for flip in (False, True):
            out = g
            for _ in range(k):
                out = [[out[n - 1 - c][r] for c in range(n)] for r in range(n)]
            if flip:
                out = [row[::-1] for row in out]
            yield out


def _key(size: int, grid: list[list[str]], to_play: str) -> str:
    s = f"{size}|{to_play}|" + "".join("".join(row) for row in grid)
    return hashlib.sha1(s.encode()).hexdigest()[:16]


def position_key(board: boards.Board, size: int, to_play: str) -> dict[str, str]:
    g = _grid(board, size)
    return {
        "exact": _key(size, g, to_play),
        "canonical": min(_key(size, s, to_play) for s in _symmetries(g)),
    }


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


def position_hashes(size: int, setup: dict[str, list[str]], moves: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [position_key(b, size, tp) for b, tp in replay(size, setup, moves)]
