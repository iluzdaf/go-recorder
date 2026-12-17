"""Explanations for the sente-and-gote moments (sente.py), in the same style as the group-safety moments:
checked facts, the LLM writes, the same checks reject bad notes.

The app shows two boards: the better move and how play goes on, and your move with what happened next (the
opponent's best reply, or for a gote move the real next moves), with the opponent's last move marked.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .coach import coach_facts, line_purposes, play_line
from .coach_writer import RULES

SENTE_RULES = RULES + """
You may use the words sente and gote, but explain them in plain words the first time ("sente, a move they have to
answer").
"""   # the story for each kind of sente moment is in coach_writer.STORIES

SENTE_RULES_PLAIN = RULES + """
This player is weaker than 15 kyu: don't use the words sente, gote or initiative at all. Say it plainly, as a club
teacher would: "this could wait, the bigger move was elsewhere", "this threat needed an answer".
"""
PLAIN_AVOID = ["sente", "gote", "initiative"]


def sente_facts(moment: dict[str, Any], rows: list[dict[str, Any]], pats: dict, game: dict[str, Any],
                deep_dir: Path) -> dict[str, Any] | None:
    from .board import gtp_to_rc, replay
    row = next((r for r in rows if r["move_number"] == moment["move_number"]), None)
    if row is None:
        return None
    f = coach_facts(rows, pats, {game["game_id"]: game}, [row], deep_dir)[0]
    size, me = game["board_size"], row["color"]
    opp = "W" if me == "B" else "B"
    board = next(b.copy() for k, (b, _) in enumerate(replay(size, game["setup"], game["moves"]))
                 if k == row["move_number"] - 1)
    after = board.copy()
    rc = gtp_to_rc(row["move"])
    if rc:
        after.play(rc[0], rc[1], me.lower())
    f["best_line"] = play_line(board, me, moment["best_pv"])
    f["best_line_purposes"] = line_purposes(game, row["move_number"], me, f["best_line"])
    f["punish_line"] = play_line(after, opp, moment.get("after_line") or [])
    f["punish_line_purposes"] = line_purposes(game, row["move_number"], opp, f["punish_line"], after_move=row["move"])
    for k in ("human_at_your_level", "territory_map_flips", "groups_that_swung_after_your_move", "candidates_200_visits"):
        f.pop(k, None)
    f["territory_map_flips"] = {"became_theirs": [], "became_yours": []}
    kind = moment["kind"]
    f["moment_type"] = kind
    s: dict[str, Any] = {"their_last_move": moment.get("last")}
    if kind == "answered":
        t = moment["their_threat"]
        s["their_move_threatened"] = "nothing bigger than the best move elsewhere"
        s["if_you_had_played_elsewhere_their_best_next_move_was"] = t["follow_up"]
        s["part_of_a_run"] = ("yes: you answered like this several moves in a row while the same bigger move waited"
                              if len(moment.get("run", [])) >= 3 else "no")
        s["what_punish_line_shows"] = "after your answer, the opponent's best move"
    elif kind == "ignored":
        t = moment["their_threat"]
        s["their_move_threatened"] = "a follow-up next to it that is bigger than any move elsewhere"
        s["their_follow_up_if_left"] = t["follow_up"]
        s["what_punish_line_shows"] = "after your move elsewhere, the opponent's best move (often the follow-up)"
    else:
        s["your_move_needed_an_answer"] = False
        s["better_move_needed_an_answer"] = True
        s["what_punish_line_shows"] = "the real next moves of the game: the opponent took the initiative"
    f["sente"] = s
    return f


def ensure_sente_notes(data: Path, game: dict[str, Any], rows: list[dict[str, Any]], moments: list[dict[str, Any]],
                       cfg: dict[str, Any], write: bool) -> tuple[dict, dict]:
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
    facts = [f for f in (sente_facts(m, rows, pats, game, data / "deep") for m in moments) if f]
    from .coach_writer import plain_level
    plain = plain_level(game["me"]["rank"])
    if plain:
        for f in facts:
            f["words_not_to_use"] = PLAIN_AVOID
    facts_by = {f["move_number"]: f for f in facts}
    path = data / "derived" / "sente_notes" / f"{gid}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    notes = {n["move_number"]: n for n in json.loads(path.read_text())} if path.exists() else {}
    if write and facts:
        try:
            got = write_notes(facts, path, llm.runner(cfg), llm.author(cfg),
                              rules=SENTE_RULES_PLAIN if plain else SENTE_RULES)
            notes = {n["move_number"]: n for n in got}
        except Exception as e:  # noqa: BLE001
            print(f"  couldn't write sente explanations ({e}); showing the ones already cached")
    from .coach_writer import fill_missing
    return facts_by, fill_missing(facts_by, notes)


