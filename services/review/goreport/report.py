"""Build the HTML report card from data/derived/*.jsonl and the game records.

Sections: how accurate you are, why you lost points, keeping your groups safe, your biggest mistakes by reason,
then all games and a collapsed "How this is calculated". No comparison with opponents.
"""

from __future__ import annotations

import html
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .board import replay
from .board_svg import coords_svg
from .report_style import build_style_section, dimensions, mistake_shape, style_moves
from .report_why import COSTLY, LIKELY_SUB, REASON_COLOR, REASON_HINT, HOW_LABEL, MISS_LABEL, MISSES, build_why_section, costly_moves, reach_of

PHASES = ["opening", "middlegame", "endgame"]
DECIDED = 0.10  # positions where the mover's winrate is <10% or >90% are 'already decided'
ACCURACY_SCALE = 5.0  # same as game_report: move accuracy = 100 * exp(-points lost / 5)
SIZE_COLOR = {9: "#9c9c9c", 13: "var(--series-2)", 19: "var(--series-1)"}
# Your mistakes judged against what players at your level find (KataGo's human-style model).
STRENGTH = [
    ("within", "Within reach", "#d62728", "Players at your level often find the better move. Study these.", {"missed_findable"}),
    ("between", "In between", "#e6a020", "Sometimes found at your level, or a mistake most players at your level make too.",
     {"missed", "rank_typical_error"}),
    ("beyond", "Beyond your level for now", "#9c9c9c", "Rarely found at your level. Fine to skip for now.", {"beyond_rank"}),
]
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


def _load_jsonl(p: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def _f(x, nd=1, suffix=""):
    return "–" if x is None else f"{x:.{nd}f}{suffix}"


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))




def accuracy(loss: float) -> float:
    return 100.0 * math.exp(-max(0.0, loss) / ACCURACY_SCALE)


def _acc(rows: list[dict[str, Any]]) -> float | None:
    return _mean(accuracy(r["point_loss"]) for r in rows)


# ---------- charts -------------------------------------------------------------

def bar(label: str, value: float | None, sub: str = "", color: str = "var(--series-1)") -> str:
    if value is None:
        return ""
    return (f"<div class='bar'><div class='lab'>{label}</div><div class='track'><div class='fill' "
            f"style='width:{max(0, min(100, value)):.1f}%;background:{color}'></div></div>"
            f"<div class='val'><b>{value:.0f}</b> <span class='note'>{sub}</span></div></div>")


def accuracy_chart(points: list[tuple[str, int, float, str]]) -> str:
    """Accuracy per game over time (dots coloured by board size) with a 5-game rolling line for each size."""
    W, H, L, R, T, B = 1000, 260, 44, 16, 14, 34
    n = len(points)
    if n < 2:
        return ""
    lo = 20 if min(p[2] for p in points) >= 25 else 0
    x = lambda i: L + i * (W - L - R) / (n - 1)  # noqa: E731
    y = lambda v: T + (H - T - B) * (1 - (v - lo) / (100 - lo))  # noqa: E731
    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Accuracy per game over time">']
    for tick in range(lo, 101, 20):
        out.append(f'<line x1="{L}" x2="{W-R}" y1="{y(tick):.1f}" y2="{y(tick):.1f}" stroke="var(--grid)"/>'
                   f'<text x="{L-6}" y="{y(tick)+4:.1f}" text-anchor="end">{tick}</text>')
    for size in (9, 13, 19):
        idx = [i for i, p in enumerate(points) if p[1] == size]
        if len(idx) < 5:
            continue
        roll = []
        for k, i in enumerate(idx):
            win = [points[j][2] for j in idx[max(0, k - 4): k + 1]]
            roll.append((i, sum(win) / len(win)))
        path = " ".join(f"{'M' if k == 0 else 'L'}{x(i):.1f},{y(v):.1f}" for k, (i, v) in enumerate(roll))
        out.append(f'<path d="{path}" fill="none" stroke="{SIZE_COLOR[size]}" stroke-width="2.5"/>')
    for i, (d, size, v, label) in enumerate(points):
        out.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="4" fill="{SIZE_COLOR[size]}" fill-opacity=".45">'
                   f'<title>{_e(d)} · {_e(label)}\naccuracy {v:.0f}</title></circle>')
    last = None
    for i in range(n):
        month = (points[i][0] or "")[:7]
        quarter = (month[:4], (int(month[5:7]) - 1) // 3) if len(month) == 7 else None
        if quarter and quarter != last:
            out.append(f'<text x="{x(i):.1f}" y="{H-12}" text-anchor="middle">{_e(month)}</text>')
            last = quarter
    out.append("</svg>")
    return "".join(out)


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



# ---------- sections ------------------------------------------------------------

def accuracy_section(mine: list[dict[str, Any]], game_rows: list[dict[str, Any]], acc_by_game: dict[str, float],
                     contested) -> str:
    H = ["<h2>How accurate you are</h2><div class='card'>"]
    overall = _acc(mine)
    recent = [acc_by_game[g["game_id"]] for g in sorted(game_rows, key=lambda g: (g["date"] or "", g["filename"]))
              if g["game_id"] in acc_by_game][-10:]
    H.append(f"<div style='display:flex;gap:28px;align-items:baseline;flex-wrap:wrap'><div><div class='big'>{_f(overall, 0)}</div>"
             "<div class='note'>accuracy over all your games</div></div>"
             + (f"<div><div style='font-size:28px;font-weight:650'>{_f(_mean(recent), 0)}</div>"
                f"<div class='note'>your last {len(recent)} games</div></div>" if len(recent) >= 5 else "") + "</div>")

    shape = mistake_shape(mine, contested)
    if shape:   # steady or swingy: how much of what you lose comes from single big mistakes
        H.append("<p>" + ("Most of what you lose comes from a few big mistakes, not steady small slips. Slow down and "
                          "read when stones are short of liberties." if shape["swing"] >= 0.5 else
                          "Your losses are a mix: steady small slips, plus a big mistake now and then."
                          if shape["swing"] >= 0.25 else
                          "Your losses come as steady small slips rather than a few big mistakes.") + "</p>")

    H.append("<h3>Opening, middlegame, endgame</h3>")
    for ph in PHASES:
        H.append(bar(ph.capitalize(), _acc([r for r in mine if r["phase"] == ph])))
    H.append("<h3>By board size</h3>")
    games_by_size = Counter(g["board_size"] for g in game_rows)
    for s in (9, 13, 19):
        rs = [r for r in mine if r["board_size"] == s]
        if rs:
            H.append(bar(f"{s}x{s}", _acc(rs), f"{games_by_size[s]} game{'s' if games_by_size[s] != 1 else ''}",
                         SIZE_COLOR[s]))
    H.append("<p class='note'>Smaller boards have less at stake per move, so the same play scores higher there.</p>")

    trend = [(g["date"], g["board_size"], acc_by_game[g["game_id"]], f'{g["board_size"]}x{g["board_size"]} vs {g["opponent"]}')
             for g in sorted(game_rows, key=lambda g: (g["date"] or "", g["filename"])) if g["game_id"] in acc_by_game]
    if len(trend) >= 2:
        H.append("<h3>Over time</h3><div class='legend'>" + "".join(
            f"<span><span class='sw' style='background:{SIZE_COLOR[s]}'></span>{s}x{s}</span>"
            for s in (9, 13, 19) if any(t[1] == s for t in trend)) + "<span>line: average of the last 5 games on that board</span></div>")
        H.append(accuracy_chart(trend))
        H.append("<p class='note'>Higher is better. Hover a dot for the game.</p>")

    errs = [r for r in contested(mine) if r["point_loss"] > COSTLY and r["rank_relative"]]
    if errs:
        cnt = {key: sum(r["rank_relative"] in tags for r in errs) for key, *_, tags in STRENGTH}
        n = sum(cnt.values()) or 1
        H.append("<h3>Relative to your strength</h3>")
        H.append(f"<p>Of your costly mistakes, <b>{100*cnt['within']/n:.0f}%</b> had a better move that players at your level "
                 "often find. Those are the ones to study first.</p>")
        H.append("<div class='split'>" + "".join(
            f"<div style='width:{100*cnt[key]/n:.1f}%;background:{col}' title='{_e(label)}: {cnt[key]}'></div>"
            for key, label, col, *_ in STRENGTH if cnt[key]) + "</div>")
        H.append("<table style='max-width:760px'>" + "".join(
            f"<tr><td><span class='sw' style='background:{col}'></span><b>{label}</b></td>"
            f"<td class='n'>{100*cnt[key]/n:.0f}%</td><td class='note'>{desc}</td></tr>"
            for key, label, col, desc, _ in STRENGTH) + "</table>")
    H.append("</div>")
    return "".join(H)


def _notes_for(data: Path, gid: str, cache: dict) -> dict[int, dict]:
    """Written explanations already cached for a game (game reports first, then the old report-card notes)."""
    if gid not in cache:
        notes = {}
        cn = data / "derived" / "coach_notes.json"
        if cn.exists():
            notes.update({n["move_number"]: n for n in json.loads(cn.read_text()) if n["game_id"] == gid})
        gp = data / "derived" / "game_notes" / f"{gid}.json"
        if gp.exists():
            notes.update({n["move_number"]: n for n in json.loads(gp.read_text())})
        cache[gid] = notes
    return cache[gid]


def mistakes_section(data: Path, costly: list[dict[str, Any]], rows: list[dict[str, Any]], pats: list[dict[str, Any]],
                     games_by_id: dict[str, Any], per_reason: int = 3) -> str:
    from .coach import coach_facts
    from .game_report import page_name
    from .report_coach import note_card

    pats_by = {(p["game_id"], p["move_number"]): p for p in pats}
    notes_cache: dict = {}
    H = ["<h2>Your biggest mistakes</h2><p class='note'>Your costliest moves while the game was still undecided, grouped by "
         "what you missed. Mistakes within reach at your level come first, and ones that are hard to see at your level "
         "are left out. Red ✕ is your move, the green ring the better move, 2 and 3 how it continues.</p>"]
    for key in (*MISSES, "bigger"):
        picks, seen = [], set()
        for r in sorted((m for m in costly if m["miss"] == key and reach_of(m)[0] < 2),
                        key=lambda m: (reach_of(m)[0], -m["point_loss"])):
            if (r["game_id"], r["best_move"]) in seen:
                continue
            seen.add((r["game_id"], r["best_move"]))
            picks.append(r)
            if len(picks) == per_reason:
                break
        if not picks:
            continue
        hint = "small" if key == "bigger" else key
        H.append(f"<h3 id='why-{key}'><span class='sw' style='background:{REASON_COLOR[hint]}'></span>{_e(MISS_LABEL[key])}</h3>")
        H.append(f"<p class='note'>{_e(REASON_HINT[hint])}</p>")
        plain = []
        for r in picks:
            g = games_by_id[r["game_id"]]
            opp = g["players"]["W" if r["color"] == "B" else "B"]["name"]
            where = (f"<div class='note'><a href='games/{_e(page_name(g))}'>{_e(g['date'])} vs {_e(opp)}</a> · "
                     f"{g['board_size']}x{g['board_size']} · move {r['move_number']} · {_e(r['phase'])}"
                     + (f" · <span class='tag'>{_e(reach_of(r)[1])}</span>" if reach_of(r)[1] else "")
                     + (f" · <span class='tag'>{_e(HOW_LABEL[r['how']].lower())}</span>" if r["how"] in ("wait", "small") else "")
                     + (" · <span class='tag'>likely reason, judged from the position</span>" if r["miss_sub"] == LIKELY_SUB else "")
                     + "</div>")
            n = _notes_for(data, r["game_id"], notes_cache).get(r["move_number"])
            if n:
                game_rows = [x for x in rows if x["game_id"] == r["game_id"]]
                f = coach_facts(game_rows, pats_by, games_by_id, [r], data / "deep")
                if f:
                    card = note_card(f[0], n, g, n["lesson"], facts_details=False)
                    H.append(card.replace("<div class='card'>", "<div class='card'>" + where, 1))
                    continue
            plain.append("<div class='card'>" + where + board_svg(g, r["move_number"], r["move"], r["best_move"], r["best_pv"])
                         + f"<div>You played <b>{_e(r['move'])}</b>; the better move was <b>{_e(r['best_move'])}</b>.</div></div>")
        if plain:
            H.append("<div class='mist'>" + "".join(plain) + "</div>")
    return "".join(H)


def games_section(game_rows: list[dict[str, Any]], acc_by_game: dict[str, float], games_by_id: dict[str, Any]) -> str:
    from .game_report import page_name

    H = ["<h2>All games</h2><div class='card'><table><tr><th>Date</th><th>Board</th><th>Opponent</th><th>Result</th>"
         "<th class='n'>Accuracy</th></tr>"]
    for g in sorted(game_rows, key=lambda g: (g["date"] or "", g["filename"]), reverse=True):
        res = g["result"] or ""
        outcome = ("Won" if res.upper().startswith(g["my_color"]) else "Lost") if res[:1].upper() in "BW" and res else "–"
        gm = games_by_id.get(g["game_id"])
        opp = f"<a href='games/{_e(page_name(gm))}'>{_e(g['opponent'])}</a>" if gm else _e(g["opponent"])
        a_ = acc_by_game.get(g["game_id"])
        H.append(f"<tr><td>{_e(g['date'])}</td><td>{g['board_size']}x{g['board_size']}"
                 f"{' H' + str(g['handicap']) if g['handicap'] else ''}</td><td>{opp}</td><td>{outcome}</td>"
                 f"<td class='n'>{_f(a_, 0)}</td></tr>")
    H.append("</table></div>")
    return "".join(H)


# ---------- report --------------------------------------------------------------



def build_report(cfg: dict[str, Any], root: Path, games: list[dict[str, Any]]) -> Path:
    data = root / cfg["paths"]["data_dir"]
    rows = _load_jsonl(data / "derived" / "moves.jsonl")
    game_rows = _load_jsonl(data / "derived" / "games.jsonl")
    games_by_id = {g["game_id"]: g for g in games}
    mine = [r for r in rows if r["is_me"]]
    contested = lambda rs: [r for r in rs if DECIDED <= r["winrate_before"] <= 1 - DECIDED]  # noqa: E731
    by_game = defaultdict(list)
    for r in mine:
        by_game[r["game_id"]].append(r)
    acc_by_game = {gid: _acc(rs) for gid, rs in by_game.items()}

    pat_path = data / "derived" / "patterns.jsonl"
    pats = _load_jsonl(pat_path) if pat_path.exists() else []
    from .themes import load_picks
    waits = {(r["game_id"], m["move_number"])
             for r in (json.loads(p.read_text()) for p in sorted((data / "sente").glob("*.json")))
             for m in r["checked"] if m["fits"] and m["kind"] == "answered"} if (data / "sente").exists() else set()
    styled = style_moves(rows, games_by_id, contested)
    corners = {(m["game_id"], m["move_number"]) for m in styled if m["order_flag"]}
    costly = costly_moves(rows, pats, contested, load_picks(data), waits, corners)

    dates = [g["date"] for g in game_rows if g["date"]]
    engine = None
    for p in (data / "analysis").glob("*.json"):
        engine = json.loads(p.read_text())["engine"]
        break

    H: list[str] = []
    a = H.append
    a(f"<!DOCTYPE html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
      f"<title>Go report card</title><style>{CSS}</style></head><body><div class='viz-root'>")
    a("<h1>Go report card</h1>")
    a(f"<div class='sub'>{len(game_rows)} games · {_e(min(dates) if dates else '')} to {_e(max(dates) if dates else '')} · "
      f"<a href='games/index.html'>game reports</a></div>")

    a(accuracy_section(mine, game_rows, acc_by_game, contested))
    a(build_why_section(costly))
    a(build_style_section(dimensions(styled), games_by_id, board_svg))
    if costly:
        a(mistakes_section(data, costly, rows, pats, games_by_id))
    a(games_section(game_rows, acc_by_game, games_by_id))

    skipped = json.loads((data / "ingest_skipped.json").read_text()) if (data / "ingest_skipped.json").exists() else []
    a("<details class='note' style='margin-top:24px'><summary>How this is calculated</summary><ul>")
    a("<li><b>Accuracy</b> scores each move from 100 (the engine's choice) down: 100 × e<sup>−points lost / 5</sup>, so losing "
      "1 point scores 82, 2 points 67, 5 points 37. Averages are over every move you played.</li>")
    a(f"<li><b>Costly moves</b> lost {COSTLY:g} points or more while the game was undecided (your win chance between "
      f"{100*DECIDED:.0f}% and {100*(1-DECIDED):.0f}%).</li>")
    a("<li><b>What you missed</b> comes from board checks (ported from Kifu-Sensei, MIT) on your move and on the "
      "better move. Each costly move is counted once, under the first that fits, in this order: "
      "a group of yours next to the move unsettled or made weaker, or left in atari; the better move cut, connected or "
      "saved stones; the better move captured or gave atari. When none fits, the better move was just a bigger point. "
      "Group checks are estimated from the engine's territory map, so read them as strong hints. "
      "<b>How your move fell short</b> looks at the same moves again: it answered a move that could wait, else it was "
      "played while a bigger area was open, else it was in the right area. When no board check fits, the writer looks "
      "at the move's checked facts (the better line, the opponent's reply, groups and territory that changed) and "
      "names a likely reason only when it can quote the fact that shows it; that is a judgement, not a check, and "
      "the rest are Unclear. "
      f"{sum(1 for m in costly if m.get('likely'))} of "
      f"{sum(1 for m in costly if m.get('likely') or m['reason'] == 'other')} such moves got a likely reason.</li>")
    if engine:
        a(f"<li><b>Relative to your strength</b> uses KataGo's human-style model at {_e(engine.get('human_profile') or '')}: "
          "how often a player of that level picks the better move. It goes no weaker than 20k.</li>")
    a("<li><b>A move that could wait</b>: each of your moves that lost 2 points or more is checked. A move had to be "
      "answered when, if the other side passes, the best move right next to it beats the best move elsewhere by 4 "
      "points or more; under 2 points it could wait.</li>")
    a("<li><b>Playing style</b> compares each of your moves with the engine's better move in the same position: "
      "touching an opponent stone, leaving a new cutting point in your own stones, jumping 2+ lines from your nearest "
      "stone, and the opening line.</li>")
    a("<li><b>Corner, side, center</b>: an opening move that left a corner or side with room (a band of 6 lines along "
      "each edge on 19x19, 5 on 13x13, with at most one stone) for a smaller area, when the better move took it, counts "
      "as too small. 9x9 is left out.</li>")
    a("<li><b>Steady or big mistakes</b>: the share of points lost on undecided moves that came from single moves "
      "losing 10+ points.</li>")
    if engine:
        a(f"<li>{_e(engine['version'])}, network {_e(engine['model'])}, {engine['max_visits']} visits per position. "
          "Komi and rules come from each SGF (Japanese if missing).</li>")
    a("</ul>")
    if skipped:
        a("<details><summary>Files left out</summary><ul>" + "".join(
            f"<li>{_e(s['filename'])}: {_e(s['reason'])}</li>" for s in skipped) + "</ul></details>")
    a("</details></div></body></html>")

    out = root / "reports" / "report-card.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(H))
    return out
