"""Shared SVG pieces for drawing boards with coordinates."""

from __future__ import annotations

COLS = "ABCDEFGHJKLMNOPQRST"

MARK = "#1f4fd1"


def coords_svg(size: int, cell: float, pad: float) -> str:
    """Column letters above and below the board, row numbers left and right (row 1 at the bottom)."""
    fs = max(5.0, cell * 0.5)
    lo, hi = pad - cell * 0.62, pad + (size - 1) * cell + cell * 0.62
    st = f'style="fill:var(--line);font-size:{fs:.1f}px;font-family:sans-serif" text-anchor="middle"'
    out = []
    for i in range(size):
        p = pad + i * cell
        out.append(f'<text x="{p:.1f}" y="{lo + fs*0.35:.1f}" {st}>{COLS[i]}</text>'
                   f'<text x="{p:.1f}" y="{hi + fs*0.35:.1f}" {st}>{COLS[i]}</text>'
                   f'<text x="{lo:.1f}" y="{p + fs*0.35:.1f}" {st}>{size - i}</text>'
                   f'<text x="{hi:.1f}" y="{p + fs*0.35:.1f}" {st}>{size - i}</text>')
    return "".join(out)
