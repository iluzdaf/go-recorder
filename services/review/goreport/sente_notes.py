"""Explanations and cards for the sente-and-gote moments (sente.py), in the same style as the group-safety moments:
checked facts, a marked board, Claude writes, the same checks reject bad notes.

Left board: the better move and how play goes on. Right board: your move (ringed) and what happened next: the
opponent's best reply (they take the big point, or carry out their threat), or for a gote move the real next moves.
The opponent's last move gets a blue triangle on both boards.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from .coach import coach_facts, line_purposes, play_line
from .coach_writer import RULES

SENTE_RULES = RULES.replace(
    "Explain ONE of their costly moves.",
    "Explain ONE move where they gave away the initiative (sente), or didn't take it.") + """
This is a sente-and-gote moment, so the facts differ a little:
- sente.their_last_move is the opponent's move just before the player's move. It has a blue triangle on both boards;
  when you name it, list it in extra_marks.
- punish_line is what happens after the player's move (the opponent first). best_line is the better move and how
  play goes on.
- Sente means a move the other side has to answer; gote means a move they can leave, so they get to play first
  elsewhere. You may use the words sente and gote, but explain them in plain words the first time
  ("sente, a move they have to answer").
- moment_type tells which story to tell:
  * "answered": the opponent's last move threatened nothing big, the player answered right next to it anyway, and
    the bigger move was elsewhere (best_line). Say what the bigger move does, that their move could wait, and that
    answering let the opponent keep the initiative (punish_line shows what they did with it, if it says so).
    sente.part_of_a_run says whether the player kept answering like this over several moves in a row: if so, say so
    in words. End with a habit like asking "do I have to answer?" before replying.
  * "ignored": the opponent's last move threatened something (sente.their_follow_up_if_left and the punish_line
    show it), the player played elsewhere, and answering (best_line) was better. Say what the threat was and how the
    answer stops it.
  * "gote": the player's move needed no answer, so the opponent played elsewhere next (punish_line shows the real
    next moves). The better move (best_line) needed an answer: 2 in best_line is the opponent's answer, and 3 is the
    player's next move elsewhere. Say why the better move has to be answered and that the player then plays first
    elsewhere.
"""


SENTE_RULES_PLAIN = SENTE_RULES + """
This player is weaker than 15 kyu, so don't use the words sente, gote or initiative at all. Say the same thing
plainly, as a club teacher would: "an unnecessary move, and your opponent got the next big point", "this could wait,
the bigger move was ...", "a small move while a bigger one was open", "this threat needed an answer".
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
    from .coach_writer import claude_cli, write_notes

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
        c = cfg.get("coach", {})
        try:
            got = write_notes(facts, path, claude_cli(c.get("model")),
                              f"Claude ({c.get('model') or 'default model'}) via the pipeline",
                              rules=SENTE_RULES_PLAIN if plain else SENTE_RULES)
            notes = {n["move_number"]: n for n in got}
        except Exception as e:  # noqa: BLE001
            print(f"  couldn't write sente explanations ({e}); showing the ones already cached")
    return facts_by, notes


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))


CAPTION = {
    "answered": ("Better: {best}, the bigger move", "After your {you}, {opp}'s best move"),
    "ignored": ("Better: answer at {best}", "After your {you}, {opp} carries out the threat"),
    "gote": ("Better: {best}, which {opp} must answer", "After your {you}: what {opp} did next"),
}


def sente_card(f: dict[str, Any], n: dict[str, Any] | None, moment: dict[str, Any], game: dict[str, Any]) -> str:
    from .coach import check_note, group_points
    from .note_cards import _board_at, draw

    board = _board_at(game, f["move_number"])
    opp = "W" if f["you"] == "B" else "B"
    opp_name = game["players"][opp]["name"]
    last = moment.get("last")
    marks = sorted(set((n or {}).get("extra_marks", [])) | ({last} if last and last != "pass" else set()))
    best_len = n["best_len"] if n else min(3, len(f["best_line"]))
    punish_len = n["punish_len"] if n else min(3, len(f["punish_line"]))
    halo = sorted(set(group_points(f, (n or {}).get("group_stones", []))))
    shade = {"group": halo} if halo else None
    left = draw(board, f["size"], [(m["move"], m["color"]) for m in f["best_line"][:max(1, best_len)]], marks=marks,
                shade=shade)
    right = draw(board, f["size"], [(m["move"], m["color"]) for m in f["punish_line"][:punish_len]],
                 ring=f["your_move"], ring_color=f["you"], marks=marks, shade=shade)
    cap_l, cap_r = CAPTION[moment["kind"]]
    fill = {"best": f["best_move"], "you": f["your_move"], "opp": opp_name}
    H = ["<div class='card'>"]
    a = H.append
    a(f"<div class='note'>You played <b>{_e(f['your_move'])}</b>; the better move was <b>{_e(f['best_move'])}</b>.</div>")
    a("<div style='display:flex;gap:14px;flex-wrap:wrap;margin:8px 0'>")
    a(f"<figure style='margin:0'>{left}<figcaption class='note'>{_e(cap_l.format(**fill))}</figcaption></figure>")
    a(f"<figure style='margin:0'>{right}<figcaption class='note'>{_e(cap_r.format(**fill))}</figcaption></figure>")
    if n:
        missing = check_note(dict(n, extra_marks=marks), f)
        a(f"<div style='flex:1;min-width:280px;font-size:15px;line-height:1.5'><b>{_e(n['lesson'])}</b><br>{_e(n['text'])}</div></div>")
        if missing:
            a(f"<div class='note' style='color:var(--bad)'>Check failed: the text names {_e(', '.join(missing))}, which the boards don't show.</div>")
    else:
        a("<div style='flex:1;min-width:280px' class='note'>No written explanation for this one yet.</div></div>")
    a(f"<div class='note'>Blue triangle: {_e(opp_name)}'s move just before yours, and other points the text names. "
      "Your move is ringed in red.</div>")
    a("</div>")
    return "".join(H)
