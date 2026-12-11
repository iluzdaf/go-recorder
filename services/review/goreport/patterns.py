"""Run Kifu-Sensei's concept detectors over every move (schema: docs/schema.md, `move_patterns`).

For each move we record:
  findings       what the detectors observed about the move played (observations, not verdicts)
  best_findings  the same detectors run on KataGo's preferred move from the same position,
                 so the report can say what the better move would have done
  signals        a short, stable vocabulary distilled from those findings for counting
                 across games (e.g. "atari_ignored", "smaller_area", "best:capture")

Tier 2 (ownership-based) detectors only fire where the deep pass stored ownership
(your moves that lost 2+ points); everywhere else only exact geometry detectors run.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .kifusensei.board import PASS, Board, BoardError, Color, point_from_go_notation
from .kifusensei.concepts import Certainty, Finding, Salience, context_for_move, run_detectors

PATTERNS_SCHEMA_VERSION = 1

# Concepts that describe almost every move; kept in findings, never turned into signals.
BACKGROUND_ONLY = {"line_number", "board_zone", "game_phase", "liberty_count", "stone_relationship",
                   "direction_of_play"}

# Skill categories for the detectors' findings.
SKILL_OF = {
    "atari_ignored": "reading", "self_atari": "reading", "atari_given": "reading", "double_atari": "reading",
    "capture": "reading", "ladder": "reading", "ladder_fails": "reading",
    "ko_capture": "life_and_death", "own_group_unsettled": "life_and_death", "weakened_own_group": "life_and_death",
    "empty_triangle": "shape", "hane": "shape", "ponnuki": "shape", "tigers_mouth": "shape",
    "contact_play": "attack_defence", "local_swing_against": "attack_defence",
    "connection": "connection", "cut": "connection", "bamboo_joint": "connection",
    "tenuki": "direction", "smaller_area": "direction", "extension": "direction",
    "gote": "endgame",
}

# Human-readable names for the report (and for the future coach's vocabulary).
SIGNAL_LABELS = {
    "atari_ignored": "Left a group in atari",
    "self_atari": "Self-atari",
    "atari_given": "Gave atari",
    "double_atari": "Double atari",
    "capture": "Captured stones",
    "ladder": "Atari that captures in a ladder",
    "ko_capture": "Took a ko",
    "own_group_unsettled": "Own group nearby still unsettled",
    "weakened_own_group": "Move made own group weaker",
    "empty_triangle": "Empty triangle",
    "hane": "Hane",
    "ponnuki": "Ponnuki",
    "tigers_mouth": "Tiger's mouth",
    "bamboo_joint": "Bamboo joint",
    "contact_play": "Contact play",
    "local_swing_against": "Local area swung to the opponent",
    "connection": "Connected two groups",
    "cut": "Cut",
    "tenuki": "Played away (tenuki)",
    "smaller_area": "Played small while a bigger area was open",
    "extension": "Solid extension",
    "gote": "Gote (opponent can answer elsewhere)",
}
BEST_LABELS = {
    "best:capture": "KataGo's move would have captured",
    "best:atari_given": "KataGo's move would have given atari",
    "best:double_atari": "KataGo's move was a double atari",
    "best:connection": "KataGo's move would have connected",
    "best:cut": "KataGo's move would have cut",
    "best:saves_atari": "KataGo's move would have saved the group in atari",
    "best:ladder": "KataGo's move started a working ladder",
}


def _signals(findings: tuple[Finding, ...]) -> list[str]:
    out = []
    for f in findings:
        c = f.concept
        if c in BACKGROUND_ONLY:
            continue
        if c == "group_settledness":
            if f.salience == Salience.CRITICAL:
                out.append("own_group_unsettled")
        elif c == "move_in_largest_area":
            if f.salience == Salience.CRITICAL:
                out.append("smaller_area")
        elif c == "settledness_change":
            if "less settled" in f.detail:
                out.append("weakened_own_group")
        elif c == "local_ownership_swing":
            if "away from" in f.detail:
                out.append("local_swing_against")
        elif c == "sente_gote":
            if "locally gote" in f.detail:
                out.append("gote")
        elif c == "ladder":
            # The detector reads a ladder after every atari; "escapes" is the normal case, not a failed ladder.
            if "captured" in f.detail:
                out.append("ladder")
        else:
            out.append(c)
    return sorted(set(out))


def _best_signals(best: tuple[Finding, ...], played_signals: list[str]) -> list[str]:
    concepts = {f.concept for f in best}
    out = []
    for c in ("capture", "atari_given", "double_atari", "connection", "cut"):
        if c in concepts and c not in played_signals:
            out.append(f"best:{c}")
    if "ladder" in concepts and any("captured" in f.detail for f in best if f.concept == "ladder") \
            and "ladder" not in played_signals:
        out.append("best:ladder")
    if "atari_ignored" in played_signals and "atari_ignored" not in concepts:
        out.append("best:saves_atari")
    return out


def _dump(f: Finding) -> dict[str, Any]:
    return {"concept": f.concept, "label": f.label, "detail": f.detail,
            "salience": f.salience.name.lower(), "certainty": f.certainty.value}


def _move(gtp: str | None, size: int):
    if not gtp or gtp.lower() == "pass":
        return PASS
    return point_from_go_notation(gtp, size)


def patterns_for_game(game: dict[str, Any], rows: dict[int, dict[str, Any]],
                      deep: dict[str, Any] | None) -> tuple[list[dict[str, Any]], str | None]:
    size = game["board_size"]
    board = Board(size).place_setup_stones(
        black=[point_from_go_notation(v, size) for v in game["setup"]["B"]],
        white=[point_from_go_notation(v, size) for v in game["setup"]["W"]],
    )
    if game["moves"]:
        board = board.with_to_play(Color.from_letter(game["moves"][0]["color"]))
    turns = (deep or {}).get("turns", {})
    out, prev = [], None
    for i, m in enumerate(game["moves"]):
        color = Color.from_letter(m["color"])
        mv = _move(m["gtp"], size)
        detail, prev_detail = turns.get(str(i + 1)), turns.get(str(i))
        try:
            ctx = context_for_move(
                board, mv, move_number=m["move_number"], color=color, previous_move=prev,
                root_info=(detail or {}).get("rootInfo"), ownership=(detail or {}).get("ownership"),
                root_info_before=(prev_detail or {}).get("rootInfo"),
                ownership_before=(prev_detail or {}).get("ownership"),
                move_infos=(prev_detail or {}).get("moveInfos"),
            )
        except BoardError as e:
            return out, f"move {m['move_number']} ({m['gtp']}) illegal in replay: {e.__class__.__name__}"
        findings = run_detectors(ctx)
        signals = _signals(findings)
        row = rows.get(m["move_number"], {})
        best_findings: tuple[Finding, ...] = ()
        best = row.get("best_move")
        if best and best != m["gtp"]:
            try:
                bctx = context_for_move(board, _move(best, size), move_number=m["move_number"],
                                        color=color, previous_move=prev)
                best_findings = run_detectors(bctx)
            except BoardError:
                best_findings = ()
        out.append({
            "schema_version": PATTERNS_SCHEMA_VERSION,
            "game_id": game["game_id"],
            "move_number": m["move_number"],
            "is_me": m["color"] == game["me"]["color"],
            "deep": bool(detail and prev_detail),
            "signals": signals,
            "best_signals": _best_signals(best_findings, signals),
            "findings": [_dump(f) for f in findings],
            "best_findings": [_dump(f) for f in best_findings if f.concept not in BACKGROUND_ONLY],
        })
        board = ctx.board_after
        prev = mv
    return out, None


def run_patterns(data: Path, games: list[dict[str, Any]]) -> None:
    rows_by_game: dict[str, dict[int, dict[str, Any]]] = {}
    with (data / "derived" / "moves.jsonl").open() as f:
        for line in f:
            r = json.loads(line)
            rows_by_game.setdefault(r["game_id"], {})[r["move_number"]] = r
    all_rows, problems = [], []
    for g in games:
        if g["game_id"] not in rows_by_game:
            continue
        dp = data / "deep" / f"{g['game_id']}.json"
        deep = json.loads(dp.read_text()) if dp.exists() else None
        rows, problem = patterns_for_game(g, rows_by_game[g["game_id"]], deep)
        all_rows.extend(rows)
        if problem:
            problems.append({"filename": g["source"]["filename"], "problem": problem})
    out = data / "derived" / "patterns.jsonl"
    with out.open("w") as f:
        for r in all_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (data / "derived" / "patterns_problems.json").write_text(json.dumps(problems, indent=1))
    fired = Counter(s for r in all_rows if r["is_me"] for s in r["signals"] + r["best_signals"])
    mine = sum(1 for r in all_rows if r["is_me"])
    print(f"Patterns for {len(all_rows)} moves ({mine} yours, {sum(r['deep'] for r in all_rows)} with ownership)")
    for s, n in fired.most_common():
        print(f"  {s:28} {n:5}  {100*n/max(1,mine):5.1f}% of your moves")
    for p in problems:
        print(f"  stopped early: {p['filename']}: {p['problem']}")
