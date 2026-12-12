"""A few plain sentences under the win-chance chart: how the game went, from checked facts.

Facts are words, not numbers: who was ahead in each phase, where the lead changed hands, how each phase went
compared with the opponent, the moves that cost the most and the habits they teach. Claude writes the summary;
checks reject numbers other than move numbers, engine talk and coordinates that aren't in the facts.
Cached in data/derived/game_summaries/<game_id>[-for-<name>].json, keyed by a hash of the facts and the rules.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .coach_writer import COORD, ENGINE_TALK, STAT, claude_cli, level_words

SCHEMA = {"type": "object", "properties": {"summary": {"type": "string",
          "description": "3 to 5 sentences, 50 to 110 words"}}, "required": ["summary"]}

RULES = """Write a short summary of one Go game for the player who played it, {level} player (call them
"you"). It sits under a chart of their win chance through the game. Tell it like a good game-review video: the
players' styles and plans, what each side built, where the game swung and why, how it ended, and the one thing to
take away.

Rules:
- 3 to 5 sentences, 50 to 110 words, warm and plain, like a teacher summing up after a review.
- Start with the styles and the plans when the facts show a difference between the players (high vs low, territory
  vs framework, fighting vs calm). If both played alike, say what kind of game it was instead.
- Then where the game swung: name the areas of the board ("the upper right", "the center") and what happened there
  (a group lost, an area taken) only as the facts state it.
- Use ONLY the facts below. Don't invent fights, groups or reasons.
- No statistics: no percentages, points, scores or accuracy numbers. Move numbers are fine ("around move 120").
  Coordinates only if they appear in the facts.
- Never mention KataGo, an engine or an AI, and don't hedge with "expects" or "thinks".
- If the game was already decided early, say so, and keep the later mistakes in proportion. Don't call an early
  opening move decisive unless decisive_moment names it. When decisive_moment has a move, name it as the turning
  point in one sentence ("the turning point was move 142, when ..."); a board of it is shown under the summary.
- End with the habit that mattered most, woven into a natural sentence (not quoted or after a colon).
"""


_VOICE = Path(__file__).parent / "prompts" / "voice.md"
if _VOICE.exists():   # the same voice guide as the explanations; the rules above win
    RULES += ("\nVoice (written for single-move notes; the rules above win where they differ, including length):\n"
              + _VOICE.read_text().split("\n", 1)[1])


def _word(acc_me: float | None, acc_opp: float | None) -> str | None:
    if acc_me is None or acc_opp is None:
        return None
    d = acc_me - acc_opp
    return "much better than your opponent" if d >= 12 else "better than your opponent" if d >= 4 else \
        "about the same as your opponent" if d > -4 else "worse than your opponent" if d > -12 else \
        "much worse than your opponent"


def summary_facts(game, rows, mine, theirs, outcome, dec, habits, acc, phases, data: Path,
                  gradual: bool = False) -> dict[str, Any]:
    from .game_report import my_winrates

    wr = my_winrates(rows)
    by_turn = dict(wr)

    def lead_word(w):
        return "well ahead" if w >= 0.85 else "ahead" if w >= 0.6 else "close" if w > 0.4 else "behind" if w > 0.15 \
            else "well behind"

    phase_story = []
    for ph in phases:
        rs = [r for r in rows if r["phase"] == ph]
        if not rs:
            continue
        start, end = rs[0]["move_number"] - 1, rs[-1]["move_number"]
        phase_story.append({"phase": ph, "moves": f"{start + 1}-{end}",
                            "you_at_start": lead_word(by_turn.get(start, 0.5)), "you_at_end": lead_word(by_turn.get(end, 0.5)),
                            "your_play_compared": _word(acc(r for r in mine if r["phase"] == ph),
                                                        acc(r for r in theirs if r["phase"] == ph))})
    crossings = sum(1 for (_, a), (_, b) in zip(wr, wr[1:]) if (a >= 0.5) != (b >= 0.5))
    result = game.get("result") or ""
    me = game["me"]
    won = result.upper().startswith(me["color"]) if result else None
    f = {
        "you_played": "Black" if me["color"] == "B" else "White",
        "player_rank": me.get("rank"),
        "result": ("you won" if won else "you lost") + (" by resignation" if "+R" in result.upper() else "") if result else
                  "no result recorded",
        "phases": phase_story,
        "lead_changed_hands": "never" if crossings == 0 else "once" if crossings == 1 else "a few times" if crossings <= 4
                              else "many times",
        "whole_game_play_compared": _word(acc(mine), acc(theirs)),
    }
    if dec:
        f["decisive_moment"] = {"what": "turning point: you fell behind for good" if outcome == "lost" else
                                "you took the lead for good",
                                "move": dec["move_number"], "phase": dec["phase"],
                                "whose_move": "yours" if dec["is_me"] else "your opponent's"}
    if gradual:
        f["decisive_moment"] = {"what": ("you pulled ahead gradually, not with one big move" if outcome == "won" else
                                         "you fell behind gradually, not with one big move")}
    deep_path = data / "deep" / f"{game['game_id']}.json"
    f["story"] = story_facts(game, rows, json.loads(deep_path.read_text()) if deep_path.exists() else None)
    f["_visual"] = f["story"].pop("_visual", [])
    from .coach_writer import plain_level
    if plain_level(me["rank"]):
        f["words_not_to_use"] = ["sente", "gote", "initiative"]
    f["habits_to_work_on"] = [{"habit": h, "moves": [m["mv"] for m in ms]} for h, ms in list(habits.items())[:3]]
    return f


def story_boards(game: dict[str, Any], visual: list[dict[str, Any]], opp_name: str) -> str:
    """Small boards under the summary: what each side held after the opening, and each group the story says was lost
    (its stones marked), so every group the summary names is on a board."""
    import html as _h

    from .note_cards import _board_at, draw

    if not visual:
        return ""
    size = game["board_size"]
    out = ["<div style='display:flex;gap:14px;flex-wrap:wrap;margin:10px 0'>"]
    for v in visual:
        if v["kind"] == "html":
            out.append(f"<figure id='turn' style='margin:0;max-width:280px'>{v['html']}"
                       f"<figcaption class='note'>{v['caption']}</figcaption></figure>")
            continue
        b = _board_at(game, v["turn"] + 1)
        if b is None:
            continue
        if v["kind"] == "opening":
            svg = draw(b, size, [], shade={"became_yours": v["yours"], "became_theirs": v["theirs"]}, px=260)
            cap = f"After the opening (move {v['turn']}): green is yours, red is {_h.escape(opp_name)}'s"
        else:
            svg = draw(b, size, [], shade={"group": v["stones"]}, marks=v["stones"], px=260)
            who = "your" if v["whose"] == "yours" else f"{_h.escape(opp_name)}'s"
            a, z = v["moves"].split("-")
            cap = f"Moves {a} to {z}: {who} group in the {v['region']} (marked with triangles) was lost"
        out.append(f"<figure style='margin:0;max-width:260px'>{svg}<figcaption class='note'>{cap}</figcaption></figure>")
    out.append("</div>")
    return "".join(out)


def validate(text: str, facts: dict[str, Any]) -> list[str]:
    errs = []
    words = len(text.split())
    if not 40 <= words <= 125:
        errs.append(f"{words} words; keep it 50 to 110")
    rest = re.sub(r"\bmoves? \d+(?:\s*(?:-|to|and|,)\s*\d+)*", " ", text, flags=re.I)
    allowed = set(COORD.findall(json.dumps(facts)))
    bad_coords = [c for c in COORD.findall(rest) if c not in allowed]
    if bad_coords:
        errs.append("coordinates not in the facts: " + ", ".join(bad_coords))
    nums = [m.group(0) for m in STAT.finditer(COORD.sub(" ", rest))]
    if nums:
        errs.append("no numbers except move numbers ('move 45'): " + ", ".join(nums))
    banned = [w for w in facts.get("words_not_to_use", []) if re.search(rf"\b{w}", text, re.I)]
    if banned:
        errs.append("the player is a beginner; say it plainly without: " + ", ".join(banned))
    eng = ENGINE_TALK.findall(text)
    if eng:
        errs.append("don't mention the engine or hedge: " + ", ".join(eng))
    return errs


def ensure_summary(data: Path, cfg: dict[str, Any], gid: str, facts: dict[str, Any], write: bool,
                   suffix: str = "") -> str | None:
    path = data / "derived" / "game_summaries" / f"{gid}{suffix}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha1((RULES + json.dumps(facts, sort_keys=True)).encode()).hexdigest()[:12]
    old = json.loads(path.read_text()) if path.exists() else None
    if old and old.get("hash") == h:
        return old["summary"]
    if not write:
        return old["summary"] if old else None
    try:
        runner = claude_cli(cfg.get("coach", {}).get("model"), schema=SCHEMA)
        feedback = None
        for _ in range(3):
            p = f"{RULES.replace('{level}', level_words(facts.get('player_rank')))}\nFacts:\n{json.dumps(facts, ensure_ascii=False)}\n\nReturn the JSON object only."
            if feedback:
                p += f"\n\nYour previous answer failed these checks, fix them: {feedback}"
            text = runner(p)["summary"].strip()
            errs = validate(text, facts)
            if not errs:
                path.write_text(json.dumps({"summary": text, "hash": h, "facts": facts}, ensure_ascii=False, indent=1))
                print("  summary: written")
                return text
            feedback = "; ".join(errs)
        print(f"  summary: none passed the checks ({feedback})")
    except Exception as e:  # noqa: BLE001
        print(f"  summary: couldn't write ({e})")
    return old["summary"] if old else None


# ---------- the story: styles, what each side built, where it turned ------------------------------------------

REGION_NAMES = [["upper left", "top", "upper right"], ["left side", "center", "right side"],
                ["lower left", "bottom", "lower right"]]


def region_of(r: int, c: int, size: int) -> str:
    """r = row from the bottom, c = column, both 0-based."""
    band = 6 if size >= 19 else 5 if size >= 13 else 3
    def third(v):
        return 0 if v < band else 2 if v >= size - band else 1
    return REGION_NAMES[2 - third(r)][third(c)]


def _owner_grid(own: list[float], size: int, sgn: int) -> dict[tuple[int, int], float]:
    """Ownership from your side: +1 yours, -1 theirs; key (row from bottom, col)."""
    return {(size - 1 - i // size, i % size): sgn * v for i, v in enumerate(own)}


def region_control(grid: dict[tuple[int, int], float], size: int) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for (r, c), v in grid.items():
        d = out.setdefault(region_of(r, c, size), {"you": 0.0, "them": 0.0, "you_secure": 0.0, "them_secure": 0.0})
        if v > 0:
            d["you"] += v
            d["you_secure"] += v > 0.7
        else:
            d["them"] -= v
            d["them_secure"] += v < -0.7
    return out


def _holder(d: dict[str, float]) -> str:
    diff = d["you"] - d["them"]
    return "yours" if diff >= 4 else "theirs" if diff <= -4 else "shared or undecided"


def player_style(game, boards, rows, color: str) -> dict[str, str]:
    """Words for how one player played this game: high or low opening, fighting or calm, answering or elsewhere."""
    from .board import gtp_to_rc

    size = game["board_size"]
    opp = "w" if color == "B" else "b"
    mine = [r for r in rows if r["color"] == color and r["move"] and r["move"].lower() != "pass"]
    out = {}
    op = [r for r in mine if r["phase"] == "opening"]
    if size >= 13 and op:
        lines = []
        for r in op:
            rc = gtp_to_rc(r["move"])
            if rc:
                lines.append(min(rc[0], rc[1], size - 1 - rc[0], size - 1 - rc[1]) + 1)
        high = sum(x >= 4 for x in lines) / max(1, len(lines))
        out["opening_height"] = ("mostly high (4th line and above: influence)" if high >= 0.55 else
                                 "mostly low (3rd line and below: territory)" if high <= 0.3 else "a mix of high and low")
    later = [r for r in mine if r["phase"] != "opening"]
    touch = far = n = 0
    for r in later:
        rc = gtp_to_rc(r["move"])
        b = boards[r["move_number"] - 1]
        if not rc:
            continue
        n += 1
        nb = [(rc[0] + dr, rc[1] + dc) for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1))]
        touch += any(0 <= a < size and 0 <= c < size and b.get(a, c) == opp for a, c in nb)
        prev = rows[r["move_number"] - 2]["move"] if r["move_number"] >= 2 else None
        prc = gtp_to_rc(prev) if prev and prev.lower() != "pass" else None
        if prc and max(abs(prc[0] - rc[0]), abs(prc[1] - rc[1])) >= 5:
            far += 1
    if n >= 10:
        t, f = touch / n, far / n
        out["fighting"] = ("fought a lot (many moves right against the opponent's stones)" if t >= 0.6 else
                           "played calmly (few moves touching the opponent's stones)" if t <= 0.35 else "fought at times")
        out["answering"] = ("often played elsewhere instead of answering" if f >= 0.4 else
                            "usually answered locally" if f <= 0.2 else "balanced answering and playing elsewhere")
    return out


def story_facts(game: dict[str, Any], rows: list[dict[str, Any]], deep: dict[str, Any] | None) -> dict[str, Any]:
    """Who built what after the opening, the swings between ownership snapshots and the groups that died, in words."""
    from .board import replay
    from .deep import snapshot_turns

    size = game["board_size"]
    me = game["me"]["color"]
    sgn = 1 if me == "B" else -1
    boards = [b.copy() for b, _ in replay(size, game["setup"], game["moves"])]
    out: dict[str, Any] = {"styles": {"you": player_style(game, boards, rows, me),
                                      "opponent": player_style(game, boards, rows, "W" if me == "B" else "B")}}
    turns = (deep or {}).get("turns", {})
    snaps = [t for t in snapshot_turns(game, rows) if (turns.get(str(t)) or {}).get("ownership")]
    if not snaps:
        return out
    grids = {t: _owner_grid(turns[str(t)]["ownership"], size, sgn) for t in snaps}
    ctrl = {t: region_control(grids[t], size) for t in snaps}
    op_end = max((r["move_number"] for r in rows if r["phase"] == "opening"), default=snaps[0])
    t0 = min(snaps, key=lambda t: abs(t - op_end))
    c0 = ctrl[t0]
    you_sec = sum(d["you_secure"] for d in c0.values()); you_all = sum(d["you"] for d in c0.values())
    th_sec = sum(d["them_secure"] for d in c0.values()); th_all = sum(d["them"] for d in c0.values())
    shape = lambda sec, tot: ("mostly secure territory" if tot and sec / tot >= 0.6 else    # noqa: E731
                              "mostly loose, open areas (a framework, or moyo)" if tot and sec / tot <= 0.35 else
                              "some territory and some open area")
    def pts(grid, cond):
        return [f"{'ABCDEFGHJKLMNOPQRST'[c]}{r + 1}" for (r, c), v in grid.items() if cond(v)]
    visual = [{"kind": "opening", "turn": t0, "yours": pts(grids[t0], lambda v: v > 0.5),
               "theirs": pts(grids[t0], lambda v: v < -0.5)}]
    out["after_the_opening"] = {
        "around_move": t0,
        "you_hold": [k for k, d in c0.items() if _holder(d) == "yours"],
        "they_hold": [k for k, d in c0.items() if _holder(d) == "theirs"],
        "undecided": [k for k, d in c0.items() if _holder(d) == "shared or undecided"],
        "your_area_is": shape(you_sec, you_all), "their_area_is": shape(th_sec, th_all),
    }
    events = []
    for a, b in zip(snaps, snaps[1:]):
        for reg in c0:
            da = ctrl[a].get(reg); db = ctrl[b].get(reg)
            if not da or not db:
                continue
            swing = (db["you"] - db["them"]) - (da["you"] - da["them"])
            if abs(swing) < 8:
                continue
            dead_you = dead_them = 0
            for (r, c), v in grids[b].items():
                if region_of(r, c, size) != reg:
                    continue
                st = boards[b].get(r, c)
                was = grids[a].get((r, c), 0)
                if st == me.lower() and v < -0.6 and was > -0.2:
                    dead_you += 1
                if st and st != me.lower() and v > 0.6 and was < 0.2:
                    dead_them += 1
            lost_you = [f"{'ABCDEFGHJKLMNOPQRST'[c]}{r + 1}" for (r, c), v in grids[b].items()
                        if region_of(r, c, size) == reg and boards[b].get(r, c) == me.lower() and v < -0.6
                        and grids[a].get((r, c), 0) > -0.2]
            lost_them = [f"{'ABCDEFGHJKLMNOPQRST'[c]}{r + 1}" for (r, c), v in grids[b].items()
                         if region_of(r, c, size) == reg and boards[b].get(r, c) not in (None, me.lower())
                         and v > 0.6 and grids[a].get((r, c), 0) < 0.2]
            ev = {"moves": f"{a}-{b}", "region": reg, "went": "your way" if swing > 0 else "their way",
                  "size": "big" if abs(swing) >= 20 else "medium"}
            if dead_you >= 3:
                ev["what_happened"] = "a group of yours there was lost"
            elif dead_them >= 3:
                ev["what_happened"] = "a group of theirs there was lost"
            if dead_you >= 3:
                ev["_stones"], ev["_whose"] = lost_you, "yours"
            elif dead_them >= 3:
                ev["_stones"], ev["_whose"] = lost_them, "theirs"
            ev["_turn"] = b
            events.append((abs(swing), ev))
    out["big_swings"] = [e for _, e in sorted(events, key=lambda x: -x[0])[:4]]
    out["big_swings"].sort(key=lambda e: int(e["moves"].split("-")[0]))
    for e in out["big_swings"]:
        if e.get("_stones"):
            visual.append({"kind": "lost", "turn": e["_turn"], "stones": e["_stones"], "whose": e["_whose"],
                           "region": e["region"], "moves": e["moves"]})
        for k in ("_stones", "_whose", "_turn"):
            e.pop(k, None)
    out["_visual"] = visual[:3]
    fin = ctrl[snaps[-1]]
    out["at_the_end"] = {"you_hold": [k for k, d in fin.items() if _holder(d) == "yours"],
                         "they_hold": [k for k, d in fin.items() if _holder(d) == "theirs"]}
    return out
