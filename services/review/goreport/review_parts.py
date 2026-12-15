"""The review as small data files for the app, one per part, written as soon as the steps behind a part are done.

    data/review/<game_id>/overview.json   after derive    players, strength, win chance, move labels, accuracy
    data/review/<game_id>/moments.json    after patterns  the turning point and the costliest moves, with their lines
    data/review/<game_id>/groups.json     after safety    groups left weak, attacks missed, defences not needed
    data/review/<game_id>/sente.json      after sente     sente and gote moments
    data/review/<game_id>/summary.json    after summary   "how the game went", the habits to work on, what went well

moments.json is written again after safety and sente: a move shown there is left out of moments.
Written notes (the notes step) are added to the moments, groups and sente parts when they exist, so those parts are
written again after it. The app draws every board itself: a moment gives the move it happened at, the better line
and the line after the move played, plus the points to mark or shade, and the app replays the game's moves to it.
Each part is plain JSON with "schema_version", "game_id" and "part".

build() works out everything from the step outputs; with write=True it also has the LLM write what is missing
(the notes and summary steps), otherwise it only reads what is already cached.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .line_comments import attach

PARTS_SCHEMA_VERSION = 1
PARTS = ["overview", "moments", "groups", "sente", "summary"]

LABELS = ["brilliant", "best", "good", "inaccuracy", "mistake", "blunder"]
PHASES = ["opening", "middlegame", "endgame"]


def _rows(data: Path, gid: str) -> list[dict[str, Any]]:
    p = data / "derived" / "moves.jsonl"
    if not p.exists():
        return []
    return [r for r in map(json.loads, p.open()) if r["game_id"] == gid]


def _load(path: Path) -> Any:
    return json.loads(path.read_text()) if path.exists() else None


def _acc(rs: list[dict[str, Any]]) -> float | None:
    return round(sum(r["accuracy"] for r in rs) / len(rs), 1) if rs else None


def _line(moves: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"move": m["move"], "color": m["color"], "captures": m.get("captures", [])} for m in moves]


def _player(game: dict[str, Any], color: str) -> dict[str, Any]:
    p = game["players"][color]
    out = {"name": p["name"], "rank": p.get("rank"), "rank_source": "sgf" if p.get("rank") else None}
    if game["me"]["color"] == color:
        me = game["me"]
        out.update(rank=me.get("rank"), rank_source=me.get("rank_source"))
        if me.get("rank_label"):
            out["rank_label"] = me["rank_label"]
    return out


# ---------- overview ------------------------------------------------------------------------

def overview(game: dict[str, Any], rows: list[dict[str, Any]], analysis: dict[str, Any], th) -> dict[str, Any]:
    from .game_report import my_winrates, real_turning_point

    me = game["me"]["color"]
    opp = "W" if me == "B" else "B"
    mine = [r for r in rows if r["is_me"]]
    theirs = [r for r in rows if not r["is_me"]]
    outcome, dec, gradual = real_turning_point(rows, game["board_size"])
    final_lead = rows[-1]["lead_after"] * (1 if rows[-1]["is_me"] else -1) if rows else None
    result = game.get("result")
    pos = {p["turn"]: p for p in analysis["positions"]}

    def side(rs):
        c = Counter(r["label"] for r in rs)
        return {"accuracy": {"game": _acc(rs), **{ph: _acc([r for r in rs if r["phase"] == ph]) for ph in PHASES}},
                "labels": {k: c[k] for k in LABELS}}

    return {
        "you": me,
        "board_size": game["board_size"], "komi": game["komi"], "handicap": game["handicap"],
        "result": result,
        "won": result.upper().startswith(me) if result else None,
        "final_lead_for_you": round(final_lead, 1) if final_lead is not None and not result else None,
        "players": {"B": _player(game, "B"), "W": _player(game, "W")},
        "thresholds": {"inaccuracy": th[0], "mistake": th[1], "blunder": th[2]},
        "win_chance": [{"turn": t, "you": round(w, 4)} for t, w in my_winrates(rows)],
        "moves": [{"move_number": r["move_number"], "color": r["color"], "move": r["move"], "label": r["label"],
                   "point_loss": r["point_loss"], "accuracy": round(r["accuracy"], 1), "phase": r["phase"],
                   "best_move": r["best_move"], "best_line": (pos.get(r["move_number"] - 1, {}).get("top_moves") or
                                                              [{}])[0].get("pv", [])[:8]}
                  for r in rows],
        "sides": {me: side(mine), opp: side(theirs)},
        "turning_point": {"outcome": outcome, "move_number": dec["move_number"] if dec else None,
                          "gradual": gradual},
        "engine": {"visits": analysis["engine"].get("max_visits"), "human_profile": analysis["engine"].get("human_profile")},
    }


# ---------- moments --------------------------------------------------------------------------

def _moment(f: dict[str, Any], n: dict[str, Any] | None, kind: str, extra_marks: list[str] = (),
            halo: list[str] = (), shade: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """One position to show: the move played, the better line (left board) and what follows the move played (right
    board), with the points to mark. `n` is the written note, if there is one."""
    from .coach import check_note, group_points

    marks = sorted(set((n or {}).get("extra_marks", [])) | set(extra_marks))
    halo = sorted(set(halo) | set(group_points(f, (n or {}).get("group_stones", []))))
    out = {
        "move_number": f["move_number"], "kind": kind,
        "played": f["your_move"], "better": f["best_move"],
        "better_line": _line(f["best_line"]), "after_line": _line(f["punish_line"]),
        "show": {"better": n["best_len"] if n else min(3, len(f["best_line"])),
                 "after": n["punish_len"] if n else min(3, len(f["punish_line"]))},
        "marks": marks, "halo": halo, "shade": shade,
        "note": None,
    }
    if n:
        out["note"] = {"lesson": n["lesson"], "text": n["text"]}
        missing = check_note(dict(n, extra_marks=marks + [p for v in (shade or {}).values() for p in v]), f)
        if missing:   # the text names points the boards don't show: keep it out rather than confuse
            out["note"] = None
    return out


def key_moments(game, rows, data: Path, cfg, write: bool, skip: set[int] = frozenset()) -> dict[str, Any]:
    """The turning point, the biggest swing and the costliest move of each phase, once each, leaving out moves
    already shown as a group or sente moment (`skip`)."""
    from .game_report import (already_decided, biggest_by_phase, biggest_swing, corner_side_center, ensure_notes,
                              real_turning_point)
    from .proverb import label_line
    from .reasons import reach_of
    from .themes import theme_for
    from .game_report import _game_patterns

    mine = [r for r in rows if r["is_me"]]
    outcome, dec, _ = real_turning_point(rows, game["board_size"])
    phase_worst = biggest_by_phase(mine)
    swing = biggest_swing(mine) if outcome != "lost" else None
    picks = [("turning_point", dec if dec and dec["is_me"] else None), ("biggest_swing", swing)] + \
            [(f"biggest_{ph}", phase_worst[ph]) for ph in PHASES]
    picks = [(why, r if r and r["move_number"] not in skip else None) for why, r in picks]
    keys = [r for _, r in picks if r]
    facts, notes = ensure_notes(data, game, rows, keys, cfg, write)
    pats = _game_patterns(data, game["game_id"])
    out, seen = [], set()
    for why, r in picks:
        if not r or r["move_number"] in seen or r["move_number"] not in facts:
            continue
        seen.add(r["move_number"])
        f, n = facts[r["move_number"]], notes.get(r["move_number"])
        csc = corner_side_center(game, r)
        m = _moment(f, n, "key", shade=f["territory_map_flips"] if n and n.get("shade") else None)
        theme, source = theme_for(r, pats.get(r["move_number"]), csc_flagged=bool(csc and csc["flagged"]))
        m.update(why=why, phase=r["phase"], label=r["label"], point_loss=r["point_loss"],
                 reach=reach_of(r)[1], theme=theme, theme_source=source,
                 decided=already_decided(rows, r),
                 smaller_than_it_seems=(f["confirmed_loss_200_visits"] is not None
                                        and f["confirmed_loss_200_visits"] < 0.6 * f["point_loss"]),
                 proverb=({"text": csc["text"] if csc["flagged"] else label_line(csc), "flagged": csc["flagged"],
                           "shade": csc["shade"] if csc["flagged"] else []} if csc else None))
        out.append(m)
    attach(out, facts, notes, data, game, cfg, write)
    return {"moments": out}


def group_moments(game, rows, data: Path, cfg, write: bool, th) -> dict[str, Any] | None:
    from .coach_writer import plain_level
    from .safety import KIND_TITLE, load_safety
    from .safety_notes import ensure_group_notes

    res = load_safety(data, game["game_id"])
    if res is None:
        return None
    facts, notes = ensure_group_notes(data, game, rows, res["moments"], cfg, write, th[0]) if res["moments"] else ({}, {})
    out = []
    for mo in res["moments"]:
        f = facts.get(mo["move_number"])
        if not f:
            continue
        m = _moment(f, notes.get(mo["move_number"]), mo["kind"], extra_marks=mo["cutting_points"], halo=mo["stones"])
        m.update(title=KIND_TITLE[mo["kind"]].capitalize(), theme="groups",
                 group=mo["stones"], cutting_points=mo["cutting_points"])
        out.append(m)
    attach(out, facts, notes, data, game, cfg, write)
    intro = ("" if plain_level(game["me"]["rank"]) or not any(m["kind"] in ("weakened", "elsewhere") for m in out) else
             "A group left weak can look harmless, because it can still be saved later with exact play. In real games "
             "at your level, the attack usually comes first.")
    return {"intro": intro, "moments": out}


PLAIN_SENTE_TITLE = {
    "answered": "Answered a move that could wait",
    "ignored": "Missed a move that needed an answer",
    "gote": "Played a small move when a forcing one was there",
}


def sente_moments(game, rows, data: Path, cfg, write: bool, skip: set[int]) -> dict[str, Any] | None:
    from .coach_writer import plain_level
    from .sente import KIND_TITLE, load_sente
    from .sente_notes import ensure_sente_notes

    res = load_sente(data, game["game_id"])
    if res is None:
        return None
    moments = [m for m in res["moments"] if m["move_number"] not in skip]
    facts, notes = ensure_sente_notes(data, game, rows, moments, cfg, write) if moments else ({}, {})
    plain = plain_level(game["me"]["rank"])
    out = []
    for mo in moments:
        f = facts.get(mo["move_number"])
        if not f:
            continue
        last = mo.get("last")
        m = _moment(f, notes.get(mo["move_number"]), mo["kind"],
                    extra_marks=[last] if last and last != "pass" else [])
        m.update(title=PLAIN_SENTE_TITLE[mo["kind"]] if plain else f"You {KIND_TITLE[mo['kind']]}".capitalize(),
                 theme="sente", opponent_last=last)
        out.append(m)
    attach(out, facts, notes, data, game, cfg, write)
    intro = ("Before you answer, ask whether you have to. If not, look for the biggest move on the board." if plain else
             "Sente is a move your opponent has to answer, so you get to play first again. Gote is a move they can leave, "
             "so they play first elsewhere.")
    return {"intro": intro if out else "", "moments": out}


# ---------- summary ---------------------------------------------------------------------------

def summary(game, rows, data: Path, cfg, write: bool, key: dict, groups: dict | None, sente: dict | None) -> dict[str, Any] | None:
    """How the game went (the LLM's summary over the story facts), the habits to work on first, and what went well.
    None until the summary is written."""
    from .game_report import real_turning_point
    from .game_summary import ensure_summary, summary_facts
    from .reasons import reach_of
    from .themes import THEMES, load_picks

    mine = [r for r in rows if r["is_me"]]
    theirs = [r for r in rows if not r["is_me"]]
    by_mv = {r["move_number"]: r for r in rows}
    outcome, dec, gradual = real_turning_point(rows, game["board_size"])
    moments = (groups or {}).get("moments", []) + (sente or {}).get("moments", []) + key["moments"]
    picks = load_picks(data)
    habits: dict[str, list[dict[str, Any]]] = {}
    for m in sorted(moments, key=lambda m: -by_mv[m["move_number"]]["point_loss"]):
        habit = m.get("title") or ((m["note"] or {}).get("lesson")) or f"Your biggest {m.get('phase', '')} mistake"
        if m.get("theme_source") == "none" and picks.get((game["game_id"], m["move_number"])) in THEMES:
            m["theme"] = picks[(game["game_id"], m["move_number"])]
        habits.setdefault(habit, []).append({"mv": m["move_number"]})
    facts = summary_facts(game, rows, mine, theirs, outcome, dec, habits, lambda rs: _acc(list(rs)), PHASES, data,
                          gradual)
    visual = facts.pop("_visual", [])
    text = ensure_summary(data, cfg, game["game_id"], facts, write)
    if not text:
        return None
    focus = sorted(habits.items(), key=lambda kv: min(reach_of(by_mv[m["mv"]])[0] for m in kv[1]))
    good = []
    if groups is not None and not groups["moments"]:
        good.append("No group of yours was left in danger, and you didn't defend groups that were already safe.")
    if sente is not None and not sente["moments"]:
        good.append("You didn't answer moves that could wait, and you answered the threats that mattered.")
    brilliant = [{"move_number": r["move_number"], "move": r["move"], "usual_choice": r["human_pick"]}
                 for r in mine if r["label"] == "brilliant"]
    return {
        "text": text,
        "boards": [{k: v for k, v in b.items() if k != "html"} for b in visual],
        "habits": [{"habit": h, "moves": sorted(m["mv"] for m in ms if reach_of(by_mv[m["mv"]])[0] < 2)}
                   for h, ms in focus if any(reach_of(by_mv[m["mv"]])[0] < 2 for m in ms)],
        "went_well": good,
        "brilliant": brilliant,
    }


# ---------- all of it -------------------------------------------------------------------------

def build(cfg, data: Path, game: dict[str, Any], write: bool = False, write_summary: bool = True) -> dict[str, dict]:
    """Every part whose step outputs exist, keyed by part name."""
    from .game_report import label_game, thresholds_for

    gid = game["game_id"]
    analysis = _load(data / "analysis" / f"{gid}.json")
    rows = _rows(data, gid)
    if not analysis or not rows:
        return {}
    th = thresholds_for(game["me"]["rank"], cfg.get("game_report", {}).get("thresholds"))
    rows = label_game(rows, analysis, th)
    parts: dict[str, dict] = {"overview": overview(game, rows, analysis, th)}
    if not (data / "deep" / f"{gid}.json").exists() or not (data / "derived" / "patterns.jsonl").exists():
        return parts
    groups = group_moments(game, rows, data, cfg, write, th)
    skip = {m["move_number"] for m in (groups or {}).get("moments", [])}
    sente = sente_moments(game, rows, data, cfg, write, skip)
    skip |= {m["move_number"] for m in (sente or {}).get("moments", [])}
    parts["moments"] = key_moments(game, rows, data, cfg, write, skip)
    if groups is not None:
        parts["groups"] = groups
    if sente is not None:
        parts["sente"] = sente
    if groups is not None and sente is not None:
        s = summary(game, rows, data, cfg, write and write_summary, parts["moments"], groups, sente)
        if s:
            parts["summary"] = s
    return parts


def part_path(data: Path, gid: str, part: str) -> Path:
    return data / "review" / gid / f"{part}.json"


def export(cfg, data: Path, game: dict[str, Any], write_json) -> list[str]:
    """Write every part that is ready and changed; returns the names written."""
    written = []
    for name, body in build(cfg, data, game).items():
        doc = {"schema_version": PARTS_SCHEMA_VERSION, "game_id": game["game_id"], "part": name, **body}
        p = part_path(data, game["game_id"], name)
        if _load(p) != json.loads(json.dumps(doc)):
            write_json(p, doc)
            written.append(name)
    return written
