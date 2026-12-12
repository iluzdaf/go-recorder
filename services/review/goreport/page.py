"""Shared pieces of the game page: its CSS and the small board picture.

What is left of the all-games report card, which the online service doesn't use. Goes away with the HTML game page
once the app draws the review from the step data files.
"""

from __future__ import annotations

import html
from typing import Any

from .board import replay
from .board_svg import coords_svg

PHASES = ["opening", "middlegame", "endgame"]

CSS = """
.viz-root{color-scheme:light;--surface-0:#f7f7f5;--surface-1:#ffffff;--text-primary:#191919;--text-secondary:#666666;
--grid:#e4e4e0;--series-1:#257de0;--series-2:#f47230;--good:#008a17;--bad:#ec4647;--board:#e3c07a;--line:#5a4520;}
@media (prefers-color-scheme: dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-0:#111111;
--surface-1:#191919;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#2e2e2e;--series-1:#338ced;--series-2:#e76624;
--good:#0aac23;--bad:#eb6263;--board:#b8955a;--line:#3a2a10;}}
body{margin:0;background:var(--surface-0);}
.viz-root{font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:var(--text-primary);background:var(--surface-0);
max-width:1080px;margin:0 auto;padding:28px 20px 60px;}
h1{font-size:28px;margin:0 0 4px} h2{font-size:20px;margin:36px 0 10px} h3{font-size:16px;margin:18px 0 6px}
.sub{color:var(--text-secondary)} .card{background:var(--surface-1);border-radius:12px;padding:16px 18px;margin:12px 0;
box-shadow:0 1px 2px rgba(0,0,0,.06)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}
.tile{background:var(--surface-1);border-radius:12px;padding:14px 16px}
.tile .v{font-size:30px;font-weight:650} .tile .l{color:var(--text-secondary);font-size:13px}
.tile .c{font-size:13px;margin-top:4px}
table{border-collapse:collapse;width:100%;font-size:14px} th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--grid)}
th{color:var(--text-secondary);font-weight:500} td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.legend{display:flex;gap:16px;font-size:13px;color:var(--text-secondary);margin:4px 0}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:middle}
.mist{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px}
.mist .card{margin:0} .tag{display:inline-block;font-size:12px;padding:1px 8px;border-radius:10px;background:var(--grid)}
svg text{fill:var(--text-secondary);font-size:11px}
.note{font-size:13px;color:var(--text-secondary)}
.lead{font-size:17px;margin:0 0 6px} .big{font-size:44px;font-weight:700;line-height:1.1}
.bar{display:flex;align-items:center;gap:10px;margin:6px 0} .bar .lab{width:150px;flex:none}
.bar .track{flex:1;height:14px;background:var(--grid);border-radius:7px;overflow:hidden;max-width:520px}
.bar .fill{height:100%;background:var(--series-1);border-radius:7px} .bar .val{width:90px;flex:none;font-variant-numeric:tabular-nums}
.split{display:flex;height:22px;border-radius:6px;overflow:hidden;max-width:640px;margin:8px 0}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px}
details summary{cursor:pointer;color:var(--text-secondary)}
"""


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))


OPEN_TINT = "rgba(40,120,255,.40)"   # open corners and sides (corner, side, center)


def board_svg(game: dict[str, Any], move_number: int, played: str, best: str, pv: list[str], tint: list[str] = ()) -> str:
    """Position before `move_number`, with the played move (✕) and KataGo's best (○ + next 2 of the PV); `tint`
    points get a light blue square (open corners and sides)."""
    size = game["board_size"]
    board = None
    for k, (b, _) in enumerate(replay(size, game["setup"], game["moves"])):
        if k == move_number - 1:
            board = b
            break
    cell = 300 / (size + 1.4)
    pad = cell * 1.2
    cols = "ABCDEFGHJKLMNOPQRST"

    def xy(v):
        c = cols.index(v[0])
        r = int(v[1:])
        return pad + c * cell, pad + (size - r) * cell

    out = [f'<svg viewBox="0 0 300 300" width="100%" style="max-width:300px;background:var(--board);border-radius:6px">']
    for v in tint:
        tx, ty = xy(v)
        out.append(f'<rect x="{tx-cell/2:.1f}" y="{ty-cell/2:.1f}" width="{cell:.1f}" height="{cell:.1f}" fill="{OPEN_TINT}"/>')
    for i in range(size):
        p = pad + i * cell
        out.append(f'<line x1="{pad}" x2="{pad+(size-1)*cell:.1f}" y1="{p:.1f}" y2="{p:.1f}" stroke="var(--line)" stroke-width=".7"/>'
                   f'<line y1="{pad}" y2="{pad+(size-1)*cell:.1f}" x1="{p:.1f}" x2="{p:.1f}" stroke="var(--line)" stroke-width=".7"/>')
    out.append(coords_svg(size, cell, pad))
    for r in range(size):
        for c in range(size):
            s = board.get(r, c)
            if s:
                cx, cy = pad + c * cell, pad + (size - 1 - r) * cell
                fill = "#111" if s == "b" else "#f4f4f0"
                out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{cell*0.47:.1f}" fill="{fill}" stroke="#222" stroke-width=".6"/>')
    color = game["moves"][move_number - 1]["color"]
    stone = "#111" if color == "B" else "#f4f4f0"
    if best and best != "pass":
        bx, by = xy(best)
        out.append(f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{cell*0.45:.1f}" fill="{stone}" fill-opacity=".55" stroke="#0aac23" stroke-width="2.5"/>')
        for k, mv in enumerate(pv[1:3], start=2):
            if mv == "pass":
                continue
            px, py = xy(mv)
            out.append(f'<text x="{px:.1f}" y="{py+4:.1f}" text-anchor="middle" style="fill:#0a6a18;font-weight:700;font-size:{cell*0.6:.0f}px">{k}</text>')
    if played != "pass":
        px, py = xy(played)
        d = cell * 0.3
        out.append(f'<path d="M{px-d:.1f},{py-d:.1f} L{px+d:.1f},{py+d:.1f} M{px+d:.1f},{py-d:.1f} L{px-d:.1f},{py+d:.1f}" stroke="#d62728" stroke-width="3" stroke-linecap="round"/>')
    out.append("</svg>")
    return "".join(out)
