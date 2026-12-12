"""Explanations and cards for the "groups left weak" moments (safety.py), in the same style as the key moments:
checked facts, a marked board, Claude writes, the same checks reject bad notes.

Left board: the safe move and how it goes on. Right board: your move (ringed), the weak group shaded, its cutting
points marked, and the attack that most often kills it at your level, numbered from 1.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from .coach import coach_facts, line_purposes, play_line
from .coach_writer import RULES

GROUP_RULES = RULES.replace(
    "Explain ONE of their costly moves.",
    "Explain ONE move where they left one of their own groups weak.") + """
This is a group-safety moment, so the facts differ a little:
- weak_group: the player's group at risk. Its stones are shaded on the RIGHT board (set shade to true and you may name
  its stones). cutting_points are points where the opponent can cut it right now; name the one the story needs and
  list it in extra_marks.
- best_line is the SAFE move and how play goes on: what the player should have played to keep the group safe.
- punish_line is the ATTACK: after the player's move, the opponent's move that most often starts the group's death
  in games at the player's level, and how play goes on from there.
- weak_group.how_often_it_dies_at_your_level / after_the_safe_move say how dangerous the move was, in words. Use them
  only to choose words like "often", "usually", "much safer"; never write odds, ranks or numbers.
- weak_group.on_a_perfect_count: if it says the move looked small, be honest about it: the group can still be saved
  later with exact play, so the move looks harmless, but in real games at this level the attack usually comes first.
- weak_group.what_you_did says whether the move weakened the group itself or was played elsewhere while it was weak.
- The shading (red halo) marks weak_group's stones and nothing else. Never say shaded points become anyone's
  territory; call it "the shaded group" or "the shaded stones".
- moment_type tells which story to tell:
  * "left_weak": the player's own group was left weak (as above).
  * "missed_attack": weak_group is the OPPONENT's weak group. best_line is the attacking move the player missed and
    how it goes on; punish_line is what the opponent does after the player's move instead (often they fix the group).
    Say why the group was weak, what the attack does, and end with a habit about attacking weak groups.
  * "overcautious": weak_group is the player's own group, which was already safe. best_line is the bigger move
    elsewhere; punish_line is the opponent's best answer after the defensive move. Say why the group was already safe
    (only from the facts), that the extra move wasn't needed, and what the bigger move does. Don't call it a terrible
    mistake: it's a small habit.
For "left_weak", tell the story in this order: which group was weak and why (the cutting point or the few liberties), what the
player's move did, what the safe move does, how the attack goes. End with a short habit about keeping groups safe.
"""


GROUP_RULES_PLAIN = GROUP_RULES + """
This player is weaker than 15 kyu, so keep it plain, the way club teachers write for beginners: "fix this cut",
"this group needs one more move", "don't start a second weak group". Don't explain risk or how often groups die, and
don't explain why the move looked small or harmless on an exact count. Just say what is weak, the move that fixes it,
and what the attack does.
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
    from .coach_writer import claude_cli, write_notes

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
        c = cfg.get("coach", {})
        try:
            got = write_notes(facts, path, claude_cli(c.get("model")),
                              f"Claude ({c.get('model') or 'default model'}) via the pipeline",
                              rules=GROUP_RULES_PLAIN if plain else GROUP_RULES)
            notes = {n["move_number"]: n for n in got}
        except Exception as e:  # noqa: BLE001
            print(f"  couldn't write group explanations ({e}); showing the ones already cached")
    return facts_by, notes


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))


def group_card(f: dict[str, Any], n: dict[str, Any] | None, moment: dict[str, Any], game: dict[str, Any]) -> str:
    from .coach import check_note
    from .note_cards import _board_at, draw

    board = _board_at(game, f["move_number"])
    opp = "W" if f["you"] == "B" else "B"
    opp_name = game["players"][opp]["name"]
    marks = sorted(set((n or {}).get("extra_marks", [])) | set(moment["cutting_points"]))
    best_len = n["best_len"] if n else min(3, len(f["best_line"]))
    punish_len = n["punish_len"] if n else min(3, len(f["punish_line"]))
    from .coach import group_points
    halo = sorted(set(moment["stones"]) | set(group_points(f, (n or {}).get("group_stones", []))))
    shade = {"group": halo}
    left = draw(board, f["size"], [(m["move"], m["color"]) for m in f["best_line"][:max(1, best_len)]], marks=marks,
                shade=shade)
    right = draw(board, f["size"], [(m["move"], m["color"]) for m in f["punish_line"][:punish_len]],
                 ring=f["your_move"], ring_color=f["you"], marks=marks, shade=shade)
    H = ["<div class='card'>"]
    a = H.append
    better = "safe move" if moment["kind"] in ("weakened", "elsewhere") else "better move"
    a(f"<div class='note'>You played <b>{_e(f['your_move'])}</b>; the {better} was <b>{_e(f['best_move'])}</b>.</div>")
    a("<div style='display:flex;gap:14px;flex-wrap:wrap;margin:8px 0'>")
    how = {"missed_attack": f", {_e(opp_name)}'s best answer", "overcautious": f", {_e(opp_name)}'s best answer"}.get(
        moment["kind"], f", how {_e(opp_name)} attacks")
    a(f"<figure style='margin:0'>{left}<figcaption class='note'>{'Safe' if better == 'safe move' else 'Better'}: "
      f"{_e(f['best_move'])}</figcaption></figure>")
    a(f"<figure style='margin:0'>{right}<figcaption class='note'>After your {_e(f['your_move'])}"
      + (how if punish_len else "") + "</figcaption></figure>")
    if n:
        missing = check_note(dict(n, extra_marks=marks), f)
        a(f"<div style='flex:1;min-width:280px;font-size:15px;line-height:1.5'><b>{_e(n['lesson'])}</b><br>{_e(n['text'])}</div></div>")
        if missing:
            a(f"<div class='note' style='color:var(--bad)'>Check failed: the text names {_e(', '.join(missing))}, which the boards don't show.</div>")
    else:
        a("<div style='flex:1;min-width:280px' class='note'>No written explanation for this one yet. The shaded group "
          "is the one left weak; blue triangles mark where it can be cut.</div></div>")
    whose = {"missed_attack": "the weak enemy group", "overcautious": "your group, already safe"}.get(
        moment["kind"], "the group left weak")
    a(f"<div class='note'>Red halo: {whose}, and any other group the text talks about. Blue triangles: points the text names, including where the group "
      "can be cut. Your move is ringed in red.</div>")
    a("</div>")
    return "".join(H)
