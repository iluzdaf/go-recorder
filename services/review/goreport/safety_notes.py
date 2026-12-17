"""Explanations for the "groups left weak" moments (safety.py), in the same style as the key moments:
checked facts, the LLM writes, the same checks reject bad notes.

The app shows two boards: the safe move and how it goes on, and your move with the weak group shaded, its cutting
points marked, and the attack that most often kills it at your level.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .coach import coach_facts, line_purposes, play_line
from .coach_writer import RULES

GROUP_RULES = RULES   # the story for each kind of group moment is in coach_writer.STORIES

GROUP_RULES_PLAIN = GROUP_RULES + """
This player is weaker than 15 kyu: keep it plain, the way club teachers write for beginners ("fix this cut", "this
group needs one more move"). Don't talk about risk or how often groups die.
"""
PLAIN_AVOID = ["often dies", "usually dies", "exact play", "perfect", "at your level", "in real games", "risk"]


def _freq(p: float) -> str:
    if p >= 0.6:
        return "usually dies"
    if p >= 0.35:
        return "often dies"
    if p >= 0.15:
        return "sometimes dies"
    return "rarely dies"


def group_facts(moment: dict[str, Any], rows: list[dict[str, Any]], pats: dict, game: dict[str, Any],
                deep_dir: Path, small_loss: float) -> dict[str, Any] | None:
    row = next((r for r in rows if r["move_number"] == moment["move_number"]), None)
    if row is None:
        return None
    f = coach_facts(rows, pats, {game["game_id"]: game}, [row], deep_dir)[0]
    from .board import gtp_to_rc, replay
    size, me = game["board_size"], row["color"]
    opp = "W" if me == "B" else "B"
    board = next(b.copy() for k, (b, _) in enumerate(replay(size, game["setup"], game["moves"])) if k == row["move_number"] - 1)
    after = board.copy()
    rc = gtp_to_rc(row["move"])
    if rc:
        after.play(rc[0], rc[1], me.lower())
    f["best_move"] = moment["safe_move"]
    f["best_line"] = play_line(board, me, moment["safe_line"])
    f["best_line_purposes"] = line_purposes(game, row["move_number"], me, f["best_line"])
    if moment["kind"] in ("weakened", "elsewhere"):
        f["punish_line"] = play_line(after, opp, moment.get("attack_line") or [])
        f["punish_line_purposes"] = line_purposes(game, row["move_number"], opp, f["punish_line"], after_move=row["move"])
    f["territory_map_flips"] = {"became_theirs": list(moment["stones"]), "became_yours": []}
    f.pop("human_at_your_level", None)
    kind = moment["kind"]
    f["moment_type"] = {"weakened": "left_weak", "elsewhere": "left_weak"}.get(kind, kind)
    if kind == "missed_attack":
        f["weak_group"] = {
            "whose": "the opponent's",
            "stones": moment["stones"],
            "cutting_points": moment["cutting_points"],
            "liberties": moment["liberties"],
            "how_often_it_dies_after_your_move": _freq(moment["dies_after_move"]),
            "how_often_it_dies_after_the_attack": _freq(moment["dies_after_safe"]),
        }
        f["kind"] = "weak_group"
        return f
    if kind == "overcautious":
        f["weak_group"] = {
            "whose": "yours",
            "stones": moment["stones"],
            "liberties": moment["liberties"],
            "how_often_it_dies_after_the_move_elsewhere": _freq(moment["dies_after_safe"]),
            "on_a_perfect_count": "the defensive move gave away points",
        }
        f["kind"] = "weak_group"
        return f
    f["weak_group"] = {
        "stones": moment["stones"],
        "cutting_points": moment["cutting_points"],
        "liberties": moment["liberties"],
        "what_you_did": ("played next to the group but left it weak" if moment["kind"] == "weakened"
                         else "played elsewhere while the group was weak"),
        "how_often_it_dies_at_your_level": _freq(moment["dies_after_move"]),
        "after_the_safe_move": _freq(moment["dies_after_safe"]),
        "dies_even_with_best_defence_after_the_attack": moment.get("dies_even_with_best_defence", False),
        "on_a_perfect_count": ("the move looked small, because the group can still be saved later with exact play"
                               if row["point_loss"] < small_loss else "the move was already a big loss"),
    }
    f["kind"] = "weak_group"
    return f


def ensure_group_notes(data: Path, game: dict[str, Any], rows: list[dict[str, Any]], moments: list[dict[str, Any]],
                       cfg: dict[str, Any], write: bool, small_loss: float, suffix: str = "") -> tuple[dict, dict]:
    from . import llm
    from .coach_writer import write_notes

    gid = game["game_id"]
    pats = {}
    pp = data / "derived" / "patterns.jsonl"
    if pp.exists():
        for line in pp.open():
            p = json.loads(line)
            if p["game_id"] == gid:
                pats[(gid, p["move_number"])] = p
    facts = [f for f in (group_facts(m, rows, pats, game, data / "deep", small_loss) for m in moments) if f]
    from .coach_writer import plain_level
    plain = plain_level(game["me"]["rank"])
    if plain:
        for f in facts:
            wg = f.get("weak_group") or {}
            for k in ("how_often_it_dies_at_your_level", "after_the_safe_move", "on_a_perfect_count"):
                wg.pop(k, None)
            f["words_not_to_use"] = PLAIN_AVOID
    facts_by = {f["move_number"]: f for f in facts}
    path = data / "derived" / "group_notes" / f"{gid}{suffix}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    notes = {n["move_number"]: n for n in json.loads(path.read_text())} if path.exists() else {}
    if write and facts:
        try:
            got = write_notes(facts, path, llm.runner(cfg), llm.author(cfg),
                              rules=GROUP_RULES_PLAIN if plain else GROUP_RULES)
            notes = {n["move_number"]: n for n in got}
        except Exception as e:  # noqa: BLE001
            print(f"  couldn't write group explanations ({e}); showing the ones already cached")
    from .coach_writer import fill_missing
    return facts_by, fill_missing(facts_by, notes)


