"""Explanation cards (notes written from checked facts only), used by the game reports and the report card."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from .board import COLS, gtp_to_rc, replay
from .coach import check_note, group_points
from .board_svg import MARK, coords_svg


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))


def _board_at(game, move_number):
    for k, (b, _) in enumerate(replay(game["board_size"], game["setup"], game["moves"])):
        if k == move_number - 1:
            return b.copy()


def draw(board, size: int, seq: list[tuple[str, str]], ring: str | None = None, ring_color: str | None = None,
         marks: list[str] = (), shade: dict[str, list[str]] | None = None, px: int = 280,
         labels: list[str] | None = None) -> str:
    """Board with `seq` (gtp, colour) played and numbered 1, 2, 3 ... (or `labels`), an optional ringed stone, blue triangles."""
    b = board.copy()
    cell = px / (size + 1.4)
    pad = cell * 1.2
    xy = lambda v: (pad + COLS.index(v[0]) * cell, pad + (size - int(v[1:])) * cell)  # noqa: E731
    nums: dict[str, str] = {}
    if ring and gtp_to_rc(ring):
        r, c = gtp_to_rc(ring)
        b.play(r, c, ring_color.lower())
    for i, (mv, col) in enumerate(seq, start=1):
        rc = gtp_to_rc(mv)
        if rc is None:
            continue
        try:
            b.play(rc[0], rc[1], col.lower())
        except ValueError:
            break
        nums[mv] = labels[i - 1] if labels else str(i)
    out = [f'<svg viewBox="0 0 {px} {px}" width="{px}" style="background:var(--board);border-radius:4px;flex:none">']
    for v in (shade or {}).get("open", []):   # open corners and sides (corner, side, center)
        x, y = xy(v)
        out.append(f'<rect x="{x-cell/2:.1f}" y="{y-cell/2:.1f}" width="{cell:.1f}" height="{cell:.1f}" fill="rgba(40,120,255,.40)"/>')
    for v, colr in ((v, "rgba(214,39,40,.35)") for v in (shade or {}).get("became_theirs", [])):
        x, y = xy(v)
        out.append(f'<rect x="{x-cell/2:.1f}" y="{y-cell/2:.1f}" width="{cell:.1f}" height="{cell:.1f}" fill="{colr}"/>')
    for v in (shade or {}).get("group", []):   # a group at risk: a red halo behind each stone
        x, y = xy(v)
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{cell*0.66:.1f}" fill="rgba(214,39,40,.55)"/>')
    for v in (shade or {}).get("became_yours", []):
        x, y = xy(v)
        out.append(f'<rect x="{x-cell/2:.1f}" y="{y-cell/2:.1f}" width="{cell:.1f}" height="{cell:.1f}" fill="rgba(10,172,35,.35)"/>')
    for i in range(size):
        p = pad + i * cell
        out.append(f'<line x1="{pad:.1f}" x2="{pad+(size-1)*cell:.1f}" y1="{p:.1f}" y2="{p:.1f}" stroke="var(--line)" stroke-width=".5"/>'
                   f'<line y1="{pad:.1f}" y2="{pad+(size-1)*cell:.1f}" x1="{p:.1f}" x2="{p:.1f}" stroke="var(--line)" stroke-width=".5"/>')
    out.append(coords_svg(size, cell, pad))
    for r in range(size):
        for c in range(size):
            s = b.get(r, c)
            if not s:
                continue
            v = f"{COLS[c]}{r+1}"
            x, y = xy(v)
            fill, ink = ("#111", "#fff") if s == "b" else ("#f4f4f0", "#111")
            stroke = "#d62728" if v == ring else "#222"
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{cell*0.47:.1f}" fill="{fill}" stroke="{stroke}" '
                       f'stroke-width="{2 if v == ring else .4}"/>')
            if v in nums:
                out.append(f'<text x="{x:.1f}" y="{y+cell*0.22:.1f}" text-anchor="middle" style="fill:{ink};font-weight:700;'
                           f'font-size:{cell*(0.6 if len(nums[v]) < 3 else 0.44):.1f}px;font-family:sans-serif">{nums[v]}</text>')
            elif v in marks:
                d = cell * 0.26
                out.append(f'<path d="M{x:.1f},{y-d*1.1:.1f} L{x+d:.1f},{y+d*0.7:.1f} L{x-d:.1f},{y+d*0.7:.1f} Z" fill="none" '
                           f'stroke="{MARK}" stroke-width="{max(1.2, cell*.12):.1f}"/>')
    for v in marks:  # marks on empty points
        rc = gtp_to_rc(v)
        if rc and not b.get(*rc) and v not in nums:
            x, y = xy(v)
            d = cell * 0.26
            out.append(f'<path d="M{x:.1f},{y-d*1.1:.1f} L{x+d:.1f},{y+d*0.7:.1f} L{x-d:.1f},{y+d*0.7:.1f} Z" fill="none" '
                       f'stroke="{MARK}" stroke-width="{max(1.2, cell*.12):.1f}"/>')
    out.append("</svg>")
    return "".join(out)


def note_card(f: dict[str, Any], n: dict[str, Any], g: dict[str, Any], title: str, facts_details: bool = True,
              lead: str | None = None, tint: list[str] = ()) -> str:
    """One explanation: KataGo's line on the left, your move and the opponent's best answer on the right, then the text.
    `lead` (already HTML) goes above the text; `tint` points are shaded on the left board."""
    H = []
    a = H.append
    board = _board_at(g, f["move_number"])
    shade = f["territory_map_flips"] if n.get("shade") else None
    chk = dict(n, extra_marks=n["extra_marks"] + ((shade or {}).get("became_theirs", []) + (shade or {}).get("became_yours", [])))
    missing = check_note(chk, f)
    opp = "W" if f["you"] == "B" else "B"
    halo = group_points(f, n.get("group_stones", []))
    left = draw(board, f["size"], [(m["move"], m["color"]) for m in f["best_line"][:max(1, n["best_len"])]],
                marks=n["extra_marks"], shade={"group": halo, "open": list(tint)})
    right = draw(board, f["size"], [(m["move"], m["color"]) for m in f["punish_line"][:n["punish_len"]]],
                 ring=f["your_move"], ring_color=f["you"], marks=n["extra_marks"], shade={**(shade or {}), "group": halo})
    opp_name = g["players"][opp]["name"]
    a("<div class='card'>")
    if title:
        a(f"<div><b>{_e(title)}</b></div>")
    if facts_details:
        a(f"<div class='note'>Move {f['move_number']} · {_e(f['date'])} vs {_e(opp_name)} · you were {'Black' if f['you']=='B' else 'White'}"
          f" · you played <b>{_e(f['your_move'])}</b>, KataGo <b>{_e(f['best_move'])}</b> · lost about "
          f"{f['confirmed_loss_200_visits']:.0f} points</div>")
    else:
        a(f"<div class='note'>You played <b>{_e(f['your_move'])}</b>; the better move was <b>{_e(f['best_move'])}</b>.</div>")
    a("<div style='display:flex;gap:14px;flex-wrap:wrap;margin:8px 0'>")
    a(f"<figure style='margin:0'>{left}<figcaption class='note'>Better: {_e(f['best_move'])}</figcaption></figure>")
    a(f"<figure style='margin:0'>{right}<figcaption class='note'>After your {_e(f['your_move'])}"
      + (f", {_e(opp_name)}'s best answer" if n["punish_len"] else "") + "</figcaption></figure>")
    a(f"<div style='flex:1;min-width:280px;font-size:15px;line-height:1.5'>{lead or ''}{_e(n['text'])}</div></div>")
    if halo:
        a("<div class='note'>Red halo: the groups the text talks about.</div>")
    if missing:
        a(f"<div class='note' style='color:var(--bad)'>Check failed: the text names {_e(', '.join(missing))}, which the boards don't show.</div>")
    if facts_details:
        facts_view = {k: f[k] for k in ("lead_before_for_you", "point_loss", "confirmed_loss_200_visits", "best_line", "punish_line",
                                        "opponent_actual_reply", "candidates_200_visits", "human_20k", "signals", "best_signals",
                                        "groups_that_swung_after_your_move", "short_of_liberties_before",
                                        "findings_your_move", "findings_best_move")}
        a(f"<details><summary class='note'>Facts used</summary><pre style='white-space:pre-wrap;font-size:12px'>"
          f"{_e(json.dumps(facts_view, indent=1, ensure_ascii=False))}</pre></details>")
    a("</div>")
    return "".join(H)
