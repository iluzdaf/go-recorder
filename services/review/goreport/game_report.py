"""Single-game report (chess.com style): one game-review table (accuracy, move labels, phases), win chance, key moments.

  python -m goreport game 3c64ea48f26d          # one game, by id or part of the filename
  python -m goreport game --latest 3            # your three most recent games
  python -m goreport game --all --no-notes      # every game, without asking Claude for explanations

Writes reports/games/<date>-<opponent>-<game_id>.html and reports/games/index.html
(pages written --as another player go to reports/for-others/).
Explanations for the key moments reuse the coach pipeline (checked facts, Claude writes, checks reject bad notes),
cached per game in data/derived/game_notes/<game_id>.json.
"""

from __future__ import annotations

import html
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from .ingest import rank_to_number
from .report import CSS, PHASES, board_svg
from .report_why import reach_of

LABELS = ["brilliant", "best", "good", "inaccuracy", "mistake", "blunder"]
LABEL_TEXT = {"brilliant": "Brilliant", "best": "Best", "good": "Good", "inaccuracy": "Inaccuracy",
              "mistake": "Mistake", "blunder": "Blunder"}
LABEL_COLOR = {"brilliant": "#1baca6", "best": "#5c8f2a", "good": "#8fb35a", "inaccuracy": "#e6b422",
               "mistake": "#e58a1f", "blunder": "#d63a2f"}
BRILLIANT_RARE = 0.05      # KataGo's move is played by under 5% of players at your rank
ACCURACY_SCALE = 5.0       # move accuracy = 100 * exp(-points lost / 5): 1 pt -> 82, 2 -> 67, 5 -> 37, 10 -> 14
CONTESTED = (0.10, 0.90)


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))


# ---------- labels -----------------------------------------------------------------

def thresholds_for(rank: str | None, override: list[float] | None = None) -> tuple[float, float, float]:
    """Points lost for Inaccuracy, Mistake, Blunder. Stronger players get tighter limits."""
    if override:
        return tuple(override)  # type: ignore[return-value]
    n = rank_to_number(rank) if rank else None   # 30k -> -29, 1k -> 0, 1d -> 1
    if n is None or n <= -9:        # 10 kyu and weaker
        return (2.0, 5.0, 10.0)
    if n <= 0:                      # single-digit kyu
        return (1.5, 3.0, 6.0)
    return (1.0, 2.0, 4.0)          # dan


def human_pick_cost(pos: dict[str, Any], color: str) -> tuple[str | None, float | None]:
    """Among KataGo's candidates, the one the human model likes best, and how many points it gives away vs KataGo's top."""
    tm = [m for m in pos.get("top_moves", []) if m.get("human_prior") is not None]
    if len(tm) < 2:
        return None, None
    s = 1 if color == "B" else -1
    pick = max(tm, key=lambda m: m["human_prior"])
    return pick["move"], round(s * (pos["top_moves"][0]["score_lead_b"] - pick["score_lead_b"]), 1)


def label_move(r: dict[str, Any], th: tuple[float, float, float], pick_cost: float | None) -> str:
    loss = r["point_loss"]
    if (r["is_best"] and r["best_human_prob"] is not None and r["best_human_prob"] < BRILLIANT_RARE
            and CONTESTED[0] <= r["winrate_before"] <= CONTESTED[1] and pick_cost is not None and pick_cost >= th[0]):
        return "brilliant"
    if r["is_best"] or loss <= 0.5:
        return "best"
    if loss < th[0]:
        return "good"
    if loss < th[1]:
        return "inaccuracy"
    if loss < th[2]:
        return "mistake"
    return "blunder"


def move_accuracy(loss: float) -> float:
    return 100.0 * math.exp(-loss / ACCURACY_SCALE)


def label_game(rows: list[dict[str, Any]], analysis: dict[str, Any], th) -> list[dict[str, Any]]:
    pos = {p["turn"]: p for p in analysis["positions"]}
    out = []
    for r in rows:
        p = pos.get(r["move_number"] - 1, {})
        pick, cost = human_pick_cost(p, r["color"]) if p else (None, None)
        out.append({**r, "label": label_move(r, th, cost), "accuracy": move_accuracy(r["point_loss"]),
                    "human_pick": pick, "human_pick_cost": cost})
    return out


# ---------- key moments -------------------------------------------------------------

def my_winrates(rows: list[dict[str, Any]]) -> list[tuple[int, float]]:
    """(turn, your win chance) for every position: turn k = after k moves."""
    pts = []
    for r in rows:
        wr = r["winrate_before"] if r["is_me"] else 1 - r["winrate_before"]
        pts.append((r["move_number"] - 1, wr))
    if rows:
        last = rows[-1]
        pts.append((last["move_number"], last["winrate_after"] if last["is_me"] else 1 - last["winrate_after"]))
    return pts


def decisive_move(rows: list[dict[str, Any]]) -> tuple[str, dict[str, Any] | None]:
    """('lost', row) the move after which your win chance went below 50% and stayed there;
    ('won', row) the move after which it went above 50% and stayed there; ('steady', None) if it never crossed."""
    wr = my_winrates(rows)
    if not wr:
        return "steady", None
    final_good = wr[-1][1] >= 0.5
    # last position on the other side of 50%
    last_other = None
    for i, (_, w) in enumerate(wr):
        if (w >= 0.5) != final_good:
            last_other = i
    if last_other is None or last_other == len(wr) - 1:
        return "steady", None
    turn = wr[last_other][0]
    row = next((r for r in rows if r["move_number"] == turn + 1), None)
    if row is None:
        return "steady", None
    if not final_good and not row["is_me"]:
        # Your win chance can only fall on your own move, unless KataGo's earlier estimate was off. Blame your
        # costliest move among the few just before.
        near = [r for r in rows if r["is_me"] and turn - 4 <= r["move_number"] <= turn + 2]
        if near:
            row = max(near, key=lambda r: r["winrate_loss"])
    return ("won" if final_good else "lost"), row


TURN_MIN_SWING = 0.15                       # a turning point moves your win chance by at least this much ...
TURN_SKIP = {19: 30, 13: 16, 9: 8}          # ... and comes after these opening moves (by board size)


def real_turning_point(rows: list[dict[str, Any]], size: int) -> tuple[str, dict[str, Any] | None, bool]:
    """(outcome, move, gradual): the decisive move only when it was a real swing after the early opening.
    `gradual` is True when the lead changed for good but no single move did it."""
    outcome, dec = decisive_move(rows)
    if dec is None:
        return outcome, None, False
    swing = abs(dec["winrate_before"] - dec["winrate_after"])
    if dec["move_number"] <= TURN_SKIP.get(size, max(8, size + size // 2)) or swing < TURN_MIN_SWING:
        return outcome, None, True
    return outcome, dec, False


def biggest_swing(mine: list[dict[str, Any]], at_least: float = 0.25) -> dict[str, Any] | None:
    """Your move that dropped your win chance the most (for games you won anyway, or never lost the lead)."""
    r = max(mine, key=lambda r: r["winrate_loss"], default=None)
    return r if r and r["winrate_loss"] >= at_least else None


def swing_text(outcome: str, ahead_at_end: bool, r: dict[str, Any], has_result: bool = True) -> str:
    drop = "this move hurt your chances of winning the most."
    if outcome == "won" and has_result:
        return "You still won, but " + drop
    if ahead_at_end:
        return "You kept the lead, but " + drop
    return drop[0].upper() + drop[1:]


def biggest_by_phase(mine: list[dict[str, Any]]) -> dict[str, dict[str, Any] | None]:
    out = {}
    for ph in PHASES:
        rs = [r for r in mine if r["phase"] == ph]
        live = [r for r in rs if CONTESTED[0] <= r["winrate_before"] <= CONTESTED[1]]
        pool = live if live and max(r["point_loss"] for r in live) >= 2 else rs
        best = max(pool, key=lambda r: r["point_loss"]) if pool else None
        out[ph] = best if best and best["point_loss"] >= 2 else None
    return out


# ---------- explanations ------------------------------------------------------------

def ensure_notes(data: Path, game: dict[str, Any], rows: list[dict[str, Any]], key_rows: list[dict[str, Any]],
                 cfg: dict[str, Any], write: bool, suffix: str = "") -> tuple[dict, dict]:
    """Checked facts for each key moment (needs the deep pass); explanations written by Claude if `write`."""
    from .coach import coach_facts
    from .coach_writer import claude_cli, write_notes

    gid = game["game_id"]
    pats_path = data / "derived" / "patterns.jsonl"
    pats = {}
    if pats_path.exists():
        for line in pats_path.open():
            p = json.loads(line)
            if p["game_id"] == gid:
                pats[(gid, p["move_number"])] = p
    uniq = list({r["move_number"]: r for r in key_rows if r["point_loss"] >= 2}.values())
    facts = coach_facts(rows, pats, {gid: game}, uniq, data / "deep") if uniq else []
    facts_by = {f["move_number"]: f for f in facts}
    usable = [f for f in facts if f["confirmed_loss_200_visits"] is not None
              and f["confirmed_loss_200_visits"] >= 0.6 * f["point_loss"]]
    notes_path = data / "derived" / "game_notes" / f"{gid}{suffix}.json"
    notes_path.parent.mkdir(parents=True, exist_ok=True)
    if not notes_path.exists() and not suffix:   # reuse explanations the report card already has for this game
        cn = data / "derived" / "coach_notes.json"
        seed = [n for n in json.loads(cn.read_text()) if n["game_id"] == gid] if cn.exists() else []
        notes_path.write_text(json.dumps(seed, ensure_ascii=False, indent=1))
    if not notes_path.exists():
        notes_path.write_text("[]")
    notes = {n["move_number"]: n for n in json.loads(notes_path.read_text())}
    if write and usable:
        c = cfg.get("coach", {})
        try:
            runner = claude_cli(c.get("model"))
            got = write_notes(usable, notes_path, runner, f"Claude ({c.get('model') or 'default model'}) via the pipeline")
            notes = {n["move_number"]: n for n in got}
        except Exception as e:  # noqa: BLE001
            print(f"  couldn't write explanations ({e}); showing the ones already cached")
    return facts_by, notes


def _game_patterns(data: Path, gid: str) -> dict[int, dict[str, Any]]:
    """Board-check signals (patterns.py) for each move of one game."""
    p = data / "derived" / "patterns.jsonl"
    out = {}
    if p.exists():
        for line in p.open():
            if f'"{gid}"' in line:
                r = json.loads(line)
                if r["game_id"] == gid:
                    out[r["move_number"]] = r
    return out


# ---------- drawing -----------------------------------------------------------------

def winrate_chart(rows: list[dict[str, Any]], decisive: dict[str, Any] | None, size: int) -> str:
    W, H, L, R, T, B = 1000, 250, 40, 14, 16, 30
    wr = my_winrates(rows)
    n = max(t for t, _ in wr) or 1
    x = lambda t: L + t * (W - L - R) / n  # noqa: E731
    y = lambda v: T + (H - T - B) * (1 - v)  # noqa: E731
    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Your win chance through the game">']
    # phase bands: opening by move count, endgame from the first move KataGo sees as mostly settled
    open_end = max((r["move_number"] for r in rows if r["phase"] == "opening"), default=0)
    end_start = min((r["move_number"] - 1 for r in rows if r["phase"] == "endgame"), default=n)
    spans = [("opening", 0, open_end), ("middlegame", open_end, end_start), ("endgame", end_start, n)]
    spans = [s for s in spans if s[2] > s[1]]
    shade = {"opening": "rgba(37,125,224,.06)", "middlegame": "rgba(0,0,0,0)", "endgame": "rgba(244,114,48,.07)"}
    labelled = set()
    for ph, a, b in spans:
        out.append(f'<rect x="{x(a):.1f}" y="{T}" width="{max(0, x(b)-x(a)):.1f}" height="{H-T-B}" fill="{shade[ph]}"/>')
        if ph not in labelled and x(b) - x(a) > 60:
            out.append(f'<text x="{x(a)+4:.1f}" y="{H-B-6}">{ph}</text>')
            labelled.add(ph)
    for v in (0, .25, .5, .75, 1):
        out.append(f'<line x1="{L}" x2="{W-R}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="var(--grid)"'
                   f'{" stroke-dasharray=\"4 3\"" if v == .5 else ""}/><text x="{L-6}" y="{y(v)+4:.1f}" text-anchor="end">{int(v*100)}%</text>')
    step = 50 if n > 150 else (20 if n > 60 else 10)
    for t in range(0, n + 1, step):
        out.append(f'<text x="{x(t):.1f}" y="{H-10}" text-anchor="middle">{t}</text>')
    path = " ".join(f"{'M' if i == 0 else 'L'}{x(t):.1f},{y(w):.1f}" for i, (t, w) in enumerate(wr))
    area = path + f" L{x(wr[-1][0]):.1f},{y(0):.1f} L{x(0):.1f},{y(0):.1f} Z"
    out.append(f'<path d="{area}" fill="var(--series-1)" fill-opacity=".12"/>')
    out.append(f'<path d="{path}" fill="none" stroke="var(--series-1)" stroke-width="2"/>')
    if decisive:
        tx = x(decisive["move_number"])
        out.append(f'<line x1="{tx:.1f}" x2="{tx:.1f}" y1="{T}" y2="{H-B}" stroke="var(--text-secondary)" stroke-dasharray="3 3"/>')
    for r in rows:
        if not r["is_me"] or r["label"] in ("best", "good"):
            continue
        w = r["winrate_after"]
        col = LABEL_COLOR[r["label"]]
        out.append(f'<circle cx="{x(r["move_number"]):.1f}" cy="{y(w):.1f}" r="{5 if r["label"] != "inaccuracy" else 3.5}" '
                   f'fill="{col}" stroke="var(--surface-1)" stroke-width="1.5"><title>Move {r["move_number"]} {r["move"]}: '
                   f'{LABEL_TEXT[r["label"]]}, lost {r["point_loss"]:.1f} pts · win chance {100*r["winrate_before"]:.0f}% → '
                   f'{100*w:.0f}%</title></circle>')
    out.append(f'<text x="{L}" y="{T-4}">your win chance</text></svg>')
    return "".join(out)


EXTRA_CSS = """
.km{display:flex;gap:14px;flex-wrap:wrap;align-items:flex-start}.km .txt{flex:1;min-width:260px}
.lab{display:inline-block;font-size:12px;padding:1px 8px;border-radius:10px;color:#fff;font-weight:600}
.glance{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}
.glance table td,.glance table th{padding:4px 10px}.pct{color:var(--text-secondary);font-size:12px;margin-left:6px}
.focus{counter-reset:f;list-style:none;padding:0;margin:0}.focus li{counter-increment:f;padding:10px 0 10px 34px;
border-top:1px solid var(--grid);position:relative}.focus li:first-child{border-top:0}
.focus li::before{content:counter(f);position:absolute;left:0;width:24px;height:24px;border-radius:12px;
background:var(--series-1);color:#fff;text-align:center;font-weight:600;line-height:24px}
.tag{font-size:12px;color:var(--text-secondary);font-weight:400} h3 .tag,h4 .tag{margin-left:8px} h4{font-size:14px;margin:14px 0 6px}
.summary{font-size:15px;line-height:1.55;margin:10px 0 4px}
"""

# Weaker than 15 kyu: the same sente-and-gote moments in plain words (no sente, gote or initiative)
PLAIN_SENTE_HABIT = {
    "answered": "An unnecessary answer: your opponent got the next big point",
    "ignored": "A threat that needed an answer",
    "gote": "A small move while a bigger one was open",
}


def label_badge(label: str) -> str:
    return f"<span class='lab' style='background:{LABEL_COLOR[label]}'>{LABEL_TEXT[label]}</span>"


# ---------- page --------------------------------------------------------------------

def baselines(all_rows: list[dict[str, Any]], size: int) -> dict[str, dict[str, float | None]]:
    """Average move accuracy per phase on this board size: yours over all games, and your opponents' (players at about your level)."""
    out = {}
    for who, flag in (("you", True), ("level", False)):
        out[who] = {}
        for ph in PHASES + ["all"]:
            rs = [r for r in all_rows if r["is_me"] == flag and r["board_size"] == size and (ph == "all" or r["phase"] == ph)]
            enough = len({r["game_id"] for r in rs}) >= 2   # one game is no "usual"
            out[who][ph] = sum(move_accuracy(r["point_loss"]) for r in rs) / len(rs) if rs and enough else None
    return out


def _acc(rs):
    return sum(r["accuracy"] for r in rs) / len(rs) if rs else None


def _f(v, nd=0):
    return "–" if v is None else f"{v:.{nd}f}"


def corner_side_center(game: dict[str, Any], r: dict[str, Any]) -> dict[str, Any] | None:
    """Corner, side, center for one of your opening moves (proverb.py), None outside the opening or on 9x9."""
    from .board import replay
    from .proverb import applies, check

    n = game["board_size"]
    if r["phase"] != "opening" or not applies(n):
        return None
    for k, (b, _) in enumerate(replay(n, game["setup"], game["moves"])):
        if k == r["move_number"] - 1:
            return check([rc for _, rc in b.list_occupied_points()], n, r["move"], r["best_move"])
    return None


def rank_text(me: dict[str, Any]) -> str:
    """The rank in the report header, saying where it came from when it wasn't in the SGF."""
    if me.get("rank_source") == "estimated" and me.get("rank_label"):
        return f"played like {me['rank_label']}"
    if me.get("rank_source") == "assumed":
        return f"{me['rank']}, rank not recorded, assumed"
    return str(me["rank"])


def proverb_lead(c: dict[str, Any] | None) -> str:
    """The corner-side-center lines above an opening explanation: the break in plain words when the better move
    kept the order, then where both moves were."""
    from .proverb import label_line

    if not c:
        return ""
    if c["flagged"]:
        shaded = "Blue shading: that corner." if c["text"].startswith("Corner") else "Blue shading: that side."
        return (f"<p style='margin:0 0 4px'><b>{_e(c['text'])}</b></p>"
                f"<p class='note' style='margin:0 0 8px'>{shaded}</p>")
    return f"<p class='note' style='margin:0 0 8px'>{_e(label_line(c))}</p>"


def moment_card(title: str, why: str, r: dict[str, Any], game: dict[str, Any], facts: dict, notes: dict,
                bare: bool = False, one_theme: bool = False) -> str:
    """A key moment: heading, one line on why it matters, then the explanation card (or the board alone).
    `bare`: the card only, for a page that puts the habit in the heading itself."""
    from .report_coach import note_card

    H = [] if bare else [f"<h3>{_e(title)}</h3>"]
    a = H.append
    f, n = facts.get(r["move_number"]), notes.get(r["move_number"])
    if why:
        a(f"<p>{why}</p>")
    csc = corner_side_center(game, r)
    if one_theme and f and n:
        csc = None   # one theme per turning point: the written explanation, not also the corner-side-center lesson
    if f and n:
        a(note_card(f, n, game, "" if bare else n["lesson"], facts_details=False, lead=proverb_lead(csc),
                    tint=csc["shade"] if csc else ()))
        return "".join(H)
    a("<div class='card km'>")
    a(board_svg(game, r["move_number"], r["move"], r["best_move"], r["best_pv"], tint=csc["shade"] if csc else ()))
    a("<div class='txt'>")
    a(f"<div>{label_badge(r['label'])} Move <b>{r['move_number']}</b> · {_e(r['phase'])}</div>")
    a(f"<div style='margin-top:6px'>You played <b>{_e(r['move'])}</b>; the better move was <b>{_e(r['best_move'])}</b>.</div>")
    if csc:
        a(f"<div style='margin-top:6px'>{proverb_lead(csc)}</div>")
    if f and f["confirmed_loss_200_visits"] is not None and f["confirmed_loss_200_visits"] < 0.6 * f["point_loss"]:
        a("<div class='note'>On a closer look this one is smaller than it seems.</div>")
    elif r["point_loss"] >= 2 and not n:
        a("<div class='note'>No written explanation for this one yet.</div>")
    a("<div class='note' style='margin-top:6px'>Red ✕ is your move, the green ring the better move, 2 and 3 how it continues.</div>")
    a("</div></div>")
    return "".join(H)


def build_game_page(cfg, game: dict[str, Any], rows: list[dict[str, Any]], all_rows: list[dict[str, Any]],
                    analysis: dict[str, Any], data: Path, write_notes: bool, perspective: str | None = None,
                    summary: bool = True) -> str:
    """summary=False: don't ask the LLM for the "how the game went" summary (a cached one is still shown)."""
    me = game["me"]
    opp_c = "W" if me["color"] == "B" else "B"
    opp_name = game["players"][opp_c]["name"]
    size = game["board_size"]
    th = thresholds_for(me["rank"], cfg.get("game_report", {}).get("thresholds"))
    rows = label_game(rows, analysis, th)
    mine = [r for r in rows if r["is_me"]]
    theirs = [r for r in rows if not r["is_me"]]
    base = baselines(all_rows, size)

    outcome, dec, gradual = real_turning_point(rows, size)
    phase_worst = biggest_by_phase(mine)
    brilliant = [r for r in mine if r["label"] == "brilliant"]
    swing = biggest_swing(mine) if outcome != "lost" else None
    keys = [r for r in phase_worst.values() if r] + [r for r in (dec, swing) if r and r["is_me"]]
    facts, notes = ensure_notes(data, game, rows, keys, cfg, write_notes, f"-for-{slug(me['name'])}" if perspective else "")
    weak = weak_groups_section(cfg, data, game, rows, th, write_notes) if not perspective else None
    weak_moves = weak["moves"] if weak else set()
    sente = sente_section(cfg, data, game, rows, write_notes, weak_moves) if not perspective else None
    sente_moves = sente["moves"] if sente else set()
    by_mv = {r["move_number"]: r for r in rows}

    from .coach_writer import claude_cli, plain_level
    from .themes import SCHEMA as THEME_SCHEMA, THEMES, note_item, pick_themes, theme_for
    pats = _game_patterns(data, game["game_id"])

    # every moment of the game once, each under the habit it teaches
    moments: dict[int, dict[str, Any]] = {}
    for it in (weak["items"] if weak else []) + (sente["items"] if sente else []):
        moments.setdefault(it["mv"], it)
    for r in [dec if dec and dec["is_me"] else None, swing] + [phase_worst[ph] for ph in PHASES]:
        if not r or r["move_number"] in moments or r["move_number"] in weak_moves or r["move_number"] in sente_moves:
            continue
        n = notes.get(r["move_number"])
        csc = corner_side_center(game, r)
        theme, source = theme_for(r, pats.get(r["move_number"]), csc_flagged=bool(csc and csc["flagged"]))
        habit = n["lesson"] if n else f"Your biggest {r['phase']} mistake"
        decided = already_decided(rows, r)
        moments[r["move_number"]] = {"mv": r["move_number"], "theme": theme, "theme_source": source, "habit": habit,
                                     "html": ("<p class='note'>The game was already decided by then.</p>" if decided else "")
                                     + moment_card("", "", r, game, facts, notes, bare=True)}

    # moves no check could place: the writer picks a theme from the fixed list, from the note it already wrote
    gaps = [note_item(by_mv[m["mv"]], notes[m["mv"]]) for m in moments.values()
            if m.get("theme_source") == "none" and m["mv"] in notes]
    if gaps:
        runner = None
        if write_notes:
            try:
                runner = claude_cli(cfg.get("coach", {}).get("model"), schema=THEME_SCHEMA)
            except Exception:  # noqa: BLE001
                runner = None
        suffix = f"-for-{slug(me['name'])}" if perspective else ""
        for mv, theme in pick_themes(gaps, data / "derived" / "game_themes" / f"{game['game_id']}{suffix}.json", runner).items():
            if theme in THEMES:   # "unclear" leaves the move under Fights and reading
                moments[mv].update(theme=theme, theme_source="llm")

    final_lead = rows[-1]["lead_after"] * (1 if rows[-1]["is_me"] else -1) if rows else None
    result = game.get("result")
    if result:
        won = result.upper().startswith(me["color"])
        res_txt = f"{'You won' if won else 'You lost'} ({_e(result)})"
    else:
        res_txt = (f"No result recorded; KataGo has you {'ahead' if final_lead >= 0 else 'behind'} by "
                   f"{abs(final_lead):.0f} points at the end" if final_lead is not None else "No result recorded")

    H: list[str] = []
    a = H.append
    a(f"<!DOCTYPE html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
      f"<title>Game report{' for ' + _e(me['name']) if perspective else ''}: {_e(game['date'])} vs {_e(opp_name)}</title><style>{CSS}{EXTRA_CSS}</style></head>"
      f"<body><div class='viz-root'>")
    a(f"<div class='note'><a href='{'../games/' if perspective else ''}index.html'>All game reports</a></div>")
    if perspective:
        a(f"<div class='sub'>Game report for <b>{_e(me['name'])}</b></div>")
    a(f"<h1>{_e(game['date'])} vs {_e(opp_name)}</h1>")
    a(f"<div class='sub'>{size}x{size}{' · handicap ' + str(game['handicap']) if game['handicap'] else ''} · komi {_e(game['komi'])} · "
      f"you were {'Black' if me['color'] == 'B' else 'White'} ({_e(rank_text(me))}) · {len(rows)} moves · {res_txt}</div>")

    # At a glance: accuracy and move labels in two tables
    a(f"<h2>At a glance</h2><div class='glance'>")
    a(f"<div class='card'><b>Accuracy</b><table><tr><th></th><th class='n'>You</th><th class='n'>{_e(opp_name)}</th></tr>")
    a(f"<tr><td><b>Whole game</b></td><td class='n'><b>{_f(_acc(mine))}</b></td><td class='n'><b>{_f(_acc(theirs))}</b></td></tr>")
    for ph in PHASES:
        rs, ts = [r for r in mine if r["phase"] == ph], [r for r in theirs if r["phase"] == ph]
        if rs or ts:
            a(f"<tr><td>{ph.capitalize()}</td><td class='n'>{_f(_acc(rs))}</td><td class='n'>{_f(_acc(ts))}</td></tr>")
    a("</table>")
    if base["you"]["all"] is not None:
        a(f"<p class='note'>Your usual on {size}x{size}: {_f(base['you']['all'])}.</p>")
    a("</div>")
    c_me, c_opp = Counter(r["label"] for r in mine), Counter(r["label"] for r in theirs)
    pct = lambda c, n: f"<span class='pct'>{100*c/n:.0f}%</span>" if n else ""  # noqa: E731
    a(f"<div class='card'><b>Moves</b><table><tr><th></th><th class='n'>You</th><th class='n'>{_e(opp_name)}</th></tr>")
    for k in LABELS:
        if c_me[k] or c_opp[k]:
            a(f"<tr><td>{label_badge(k)}</td><td class='n'>{c_me[k]}{pct(c_me[k], len(mine))}</td>"
              f"<td class='n'>{c_opp[k]}{pct(c_opp[k], len(theirs))}</td></tr>")
    a("</table></div></div>")

    # The habits that cost the most, repeats merged (for the summary and Work on these first)
    ranked = sorted(moments.values(), key=lambda m: -by_mv[m["mv"]]["point_loss"])
    habits: dict[str, list[dict[str, Any]]] = {}
    for m in ranked:
        habits.setdefault(m["habit"], []).append(m)
    # Work on these first: habits with a mistake within reach at your level come first, so the advice is something
    # to act on in the next game (sorted is stable, so the costliest still leads within each level)
    focus = sorted(habits.items(), key=lambda kv: min(reach_of(by_mv[m["mv"]])[0] for m in kv[1]))
    # Positions that are hard to see at your level are left out.
    shown = [m for m in ranked if reach_of(by_mv[m["mv"]])[0] < 2]
    shown_mvs = {m["mv"] for m in shown}
    # How the game went: win chance, then the turning point with its board
    a("<h2>How the game went</h2><div class='card'>")
    a("<div class='legend'>" + "".join(f"<span><span class='sw' style='background:{LABEL_COLOR[k]}'></span>{LABEL_TEXT[k]}</span>"
                                       for k in ("inaccuracy", "mistake", "blunder", "brilliant") if c_me[k]) +
      ("<span>dashed line: " + ("turning point" if outcome == "lost" else "took the lead for good") + "</span>" if dec else "") + "</div>")
    a(winrate_chart(rows, dec, size))
    from .game_summary import ensure_summary, summary_facts
    sfacts = summary_facts(game, rows, mine, theirs, outcome, dec, habits, lambda rs: _acc(list(rs)), PHASES, data, gradual)
    from .game_summary import story_boards
    visual = sfacts.pop("_visual", [])
    summary_text = ensure_summary(data, cfg, game["game_id"], sfacts, write_notes and summary,
                                  f"-for-{slug(me['name'])}" if perspective else "")
    if summary_text:
        a(f"<p class='summary'>{_e(summary_text)}</p>")
        if dec:
            mv = dec["move_number"]
            who = "You" if dec["is_me"] else _e(opp_name)
            after = ("you were behind, and you never got the lead back" if outcome == "lost" else
                     "you were ahead, and you stayed ahead")
            more = (f" <a href='#m{mv}'>More on this move below</a>." if dec["is_me"] and mv in shown_mvs else "")
            visual.append({"kind": "html", "turn": mv - 1, "html":
                           board_svg(game, mv, dec["move"], dec["best_move"], dec["best_pv"]),
                           "caption": f"<b>Turning point, move {mv}:</b> {who} played {_e(dec['move'])}; the better move "
                                      f"was {_e(dec['best_move'])}. After this {after}.{more}"})
            visual.sort(key=lambda v: v["turn"])
        a(story_boards(game, visual, opp_name))
    a("<p class='note'>Your chance of winning after each move. Hover a dot for details.</p></div>")

    if shown:
        a("<h2>Work on these first</h2>")
        n = 0
        for habit, ms in focus:   # each habit, numbered, with its positions right under it
            ms = sorted((m for m in ms if m["mv"] in shown_mvs), key=lambda m: m["mv"])
            if not ms:
                continue
            n += 1
            a(f"<h3>{n}. {_e(habit)}</h3>")
            for m in ms:
                reach = reach_of(by_mv[m["mv"]])[1]
                a(f"<h4 id='m{m['mv']}'>Move {m['mv']}<span class='tag'>{_e(by_mv[m['mv']]['phase'])}"
                  f"{' · ' + reach if reach else ''}</span></h4>")
                a(m["html"])

    # What went well
    good = []
    if weak is not None and not weak["items"]:
        good.append("No group of yours was left in danger, and you didn't defend groups that were already safe.")
    if sente is not None and not sente["items"] and not weak_moves:
        good.append("You chose your moves well: you didn't answer moves that could wait, and answered the threats that "
                    "mattered." if plain_level(me["rank"]) else
                    "You kept sente well: no moves answered that could wait, and none left that needed an answer.")
    if good or brilliant:
        a("<h2>What went well</h2>")
        for g_ in good:
            a(f"<p>{g_}</p>")
        for r in brilliant:
            a("<div class='card km'>" + board_svg(game, r["move_number"], r["move"], r["best_move"], r["best_pv"]) +
              f"<div class='txt'><div>{label_badge('brilliant')} Move <b>{r['move_number']}</b> {_e(r['move'])}</div>"
              f"<p>The best move, and one most players at your level miss. The usual choice here, {_e(r['human_pick'])}, "
              f"gives a lot away.</p></div></div>")

    meaning = {
        "brilliant": f"KataGo's best move, found by fewer than {int(BRILLIANT_RARE*100)}% of players at your level, where the "
                     f"move they'd usually pick loses at least {th[0]:g} points",
        "best": "KataGo's top move, or within half a point of it",
        "good": f"lost under {th[0]:g} points",
        "inaccuracy": f"lost {th[0]:g} to {th[1]:g} points",
        "mistake": f"lost {th[1]:g} to {th[2]:g} points",
        "blunder": f"lost {th[2]:g} points or more",
    }
    a("<details class='note' style='margin-top:24px'><summary>How this is calculated</summary><ul>"
      + "".join(f"<li><b>{LABEL_TEXT[k]}</b>: {meaning[k]}.</li>" for k in LABELS) +
      f"<li>Limits are set for {_e(me['rank'])}; stronger players get tighter ones.</li>"
      "<li>Accuracy scores each move from 100 (KataGo's choice) down: 100 × e<sup>−points lost / 5</sup>, so losing 1 point "
      "scores 82, 2 points 67, 5 points 37. The game's accuracy is the average.</li>"
      f"<li>KataGo at {_e(analysis['engine'].get('max_visits'))} visits per position; \"your level\" uses its human-style model "
      f"({_e(analysis['engine'].get('human_profile') or '')}). Small losses can be off by a point or two.</li>"
      "<li>Explanations are written by Claude from checked facts and only for mistakes a deeper KataGo check confirms.</li>"
      "<li><b>Groups left weak</b>: KataGo counts points as if both sides play perfectly afterwards, so leaving a group weak "
      "often costs little on its count: it assumes you defend in time. Here each of your moves also gets a risk at 20k: "
      "how much more often the group dies when 20 kyu players play the game on from your move than from the safe move, "
      "times what the group and its area are worth. Only moves that look unsafe on the board (an open cut, few liberties, "
      "a group KataGo trusts less after the move) are played out, 16 times each (48 for close calls). One moment per group, the top 3. The same playouts "
      "find, at most once per game, a weak enemy group you could have attacked (it dies much more often after the "
      "attacking move) and a defensive move your group didn't need (it rarely dies at 20k after the move elsewhere, "
      "which was worth more points).</li>"
      "<li><b>Sente and gote</b>: a move is sente when it has to be answered. To test a move, the other side passes and "
      "KataGo compares the best move right next to it with the best move elsewhere; when the move next to it is clearly "
      "bigger, the move had to be answered. Moments are your moves that lost 2 points or more and either answered a move "
      "that could wait, left a move that had to be answered, or needed no answer when a move that did was there. "
      "A run of the same story counts once; up to 3 per game.</li>"
      f"<li>{_e(game['source']['filename'])} · game id {_e(game['game_id'])}</li></ul></details>")
    a("</div></body></html>")
    return "".join(H)


def weak_groups_section(cfg, data: Path, game: dict[str, Any], rows: list[dict[str, Any]], th, write: bool):
    """Group-safety moments of this game (safety.py): {"intro", "items": [{mv, theme, habit, html}], "moves"};
    None when the pass hasn't run."""
    from .safety import load_safety
    from .safety_notes import ensure_group_notes, group_card

    res = load_safety(data, game["game_id"])
    if res is None:
        return None
    moments = res["moments"]
    from .safety import KIND_TITLE

    if not moments:
        return {"intro": "", "items": [], "moves": set()}
    facts, notes = ensure_group_notes(data, game, rows, moments, cfg, write, th[0])
    from .coach_writer import plain_level
    intro = ("" if plain_level(game["me"]["rank"]) else
             "A group left weak can look harmless, because it can still be saved later with exact play. In real games "
             "at your level, the attack usually comes first." if any(m["kind"] in ("weakened", "elsewhere") for m in moments)
             else "")
    items = []
    for m in moments:
        f = facts.get(m["move_number"])
        if not f:
            continue
        items.append({"mv": m["move_number"], "theme": "groups", "habit": KIND_TITLE[m["kind"]].capitalize(),
                      "html": group_card(f, notes.get(m["move_number"]), m, game)})
    return {"intro": intro, "items": items, "moves": {m["move_number"] for m in moments}}


def sente_section(cfg, data: Path, game: dict[str, Any], rows: list[dict[str, Any]], write: bool, skip: set[int]):
    """Sente-and-gote moments of this game (sente.py), shaped like weak_groups_section's; moves already shown under
    group safety are left out."""
    from .sente import KIND_TITLE, load_sente
    from .sente_notes import ensure_sente_notes, sente_card

    res = load_sente(data, game["game_id"])
    if res is None:
        return None
    moments = [m for m in res["moments"] if m["move_number"] not in skip]
    if not moments:
        return {"intro": "", "items": [], "moves": set()}
    facts, notes = ensure_sente_notes(data, game, rows, moments, cfg, write)
    from .coach_writer import plain_level
    plain = plain_level(game["me"]["rank"])
    items = []
    for m in moments:
        f = facts.get(m["move_number"])
        if not f:
            continue
        items.append({"mv": m["move_number"], "theme": "sente",
                      "habit": PLAIN_SENTE_HABIT[m["kind"]] if plain else f"You {KIND_TITLE[m['kind']]}",
                      "html": sente_card(f, notes.get(m["move_number"]), m, game)})
    intro = ("Before you answer, ask whether you have to. If not, look for the biggest move on the board." if plain else
             "Sente is a move your opponent has to answer, so you get to play first again. Gote is a move they can leave, "
             "so they play first elsewhere.")
    return {"intro": intro, "items": items, "moves": {i["mv"] for i in items}}


def slug(name: str | None) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", name or "").strip("-").lower() or "opponent"


def page_name(game: dict[str, Any], perspective: str | None = None) -> str:
    opp = game["players"]["W" if game["me"]["color"] == "B" else "B"]["name"]
    date = f"{game['date']}-" if game.get("date") else ""
    return f"{date}{slug(opp)}-{game['game_id']}{'-for-' + slug(perspective) if perspective else ''}.html"


def pages_dir(root: Path, perspective: str | None = None) -> Path:
    """Your own game pages go to reports/games; pages written for another player stay apart in reports/for-others."""
    return root / "reports" / ("for-others" if perspective else "games")


def already_decided(rows: list[dict[str, Any]], r: dict[str, Any]) -> bool:
    """Outside the contested band, and the side ahead then stays ahead to the end (a lead later thrown away wasn't decided)."""
    if CONTESTED[0] <= r["winrate_before"] <= CONTESTED[1]:
        return False
    ahead = r["winrate_before"] > 0.5  # the mover is ahead
    me = r["is_me"]
    for x in rows:
        if x["move_number"] < r["move_number"]:
            continue
        mine = x["winrate_after"] if x["is_me"] == me else 1 - x["winrate_after"]
        if (mine > 0.5) != ahead:
            return False
    return True


def as_player(cfg, game: dict[str, Any], rows: list[dict[str, Any]], all_rows: list[dict[str, Any]], name: str):
    """The same game seen by another player (the opponent): their moves become "yours"."""
    color = next((c for c in "BW" if (game["players"][c]["name"] or "").lower() == name.lower()), None)
    if color is None:
        raise ValueError(f"{name} didn't play in {game['source']['filename']}")
    p = game["players"][color]
    rank = p.get("rank")
    me = {"color": color, "name": p["name"], "rank": rank or cfg["player"]["default_rank"],
          "rank_source": "sgf" if rank else "assumed"}
    flip = lambda rs: [{**r, "is_me": (r["player"] or "").lower() == name.lower()} for r in rs]  # noqa: E731
    return {**game, "me": me}, flip(rows), flip(all_rows)


def build_index(out_dir: Path, games: list[dict[str, Any]], game_rows: dict[str, dict[str, Any]]) -> Path:
    have = {p.name for p in out_dir.glob("*.html")}
    H = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>Game reports</title><style>{CSS}</style></head><body><div class='viz-root'><h1>Game reports</h1>"
         "<div class='card'><table><tr><th>Date</th><th>Board</th><th>Opponent</th><th>You</th><th>Result</th><th class='n'>Moves</th></tr>"]
    for g in sorted(games, key=lambda g: (g["date"] or "", g["source"]["filename"]), reverse=True):
        name = page_name(g)
        if name not in have:
            continue
        gr = game_rows.get(g["game_id"], {})
        opp = gr.get("opponent") or ""
        H.append(f"<tr><td><a href='{_e(name)}'>{_e(g['date'])}</a></td><td>{g['board_size']}x{g['board_size']}</td>"
                 f"<td>{_e(opp)}</td><td>{'Black' if g['me']['color'] == 'B' else 'White'}</td><td>{_e(g.get('result') or '')}</td>"
                 f"<td class='n'>{len(g['moves'])}</td></tr>")
    H.append("</table></div></div></body></html>")
    p = out_dir / "index.html"
    p.write_text("".join(H))
    return p


def run_game_reports(cfg, root: Path, games: list[dict[str, Any]], selected: list[dict[str, Any]], write_notes: bool,
                     perspective: str | None = None, pages: bool = True, summary: bool = True) -> list[Path]:
    """Build the game pages. pages=False only writes the explanations (the pipeline's notes and summary steps);
    summary=False leaves out writing the "how the game went" summary."""
    data = root / cfg["paths"]["data_dir"]
    all_rows = [json.loads(line) for line in (data / "derived" / "moves.jsonl").open()]
    game_rows = {g["game_id"]: g for g in map(json.loads, (data / "derived" / "games.jsonl").open())}
    out_dir = root / "reports" / "games"
    out_dir.mkdir(parents=True, exist_ok=True)
    page_dir = pages_dir(root, perspective)
    page_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for g in selected:
        ap = data / "analysis" / f"{g['game_id']}.json"
        rows = [r for r in all_rows if r["game_id"] == g["game_id"]]
        if not ap.exists() or not rows:
            print(f"  {g['source']['filename']}: not analysed yet, skipped")
            continue
        ar = all_rows
        if perspective:
            g, rows, ar = as_player(cfg, g, rows, all_rows, perspective)
            if write_notes:
                deep_for(cfg, root, g, rows)
        name = page_name(g, perspective)
        page = build_game_page(cfg, g, rows, ar, json.loads(ap.read_text()), data, write_notes, perspective,
                               summary)
        if not pages:
            continue
        p = page_dir / name
        p.write_text(page)
        paths.append(p)
        print(f"  {p.relative_to(root)}")
    if pages:
        build_index(out_dir, games, game_rows)
    return paths


def deep_for(cfg, root: Path, game: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    """Second KataGo pass (ownership) around this player's costly moves, so their key moments can be explained."""
    from .cli import write_json
    from .deep import run_deep
    from .katago import Engine, katago_version

    k = cfg["katago"]
    meta = {"name": "katago", "version": katago_version(k["binary"]), "model": Path(k["model"]).name}
    engine = Engine(k["binary"], Path(k["config"]), Path(k["model"]), k["visits"])
    try:
        run_deep([game], {game["game_id"]: rows}, engine, k["rules"], root / cfg["paths"]["data_dir"] / "deep", write_json, meta)
    finally:
        engine.close()
