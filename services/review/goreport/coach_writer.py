"""Write position explanations with the LLM (llm.py), from checked facts only, and refuse any that fail the checks.

Notes are cached in data/derived/coach_notes.json by (game_id, move_number) and the facts' hash: a note is only
rewritten when its facts change. Hand-edited notes are kept as long as their facts don't change.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Callable

from .board import COLS
from .claims import claim_errors, grounded
from .coach import check_note, check_numbers, stones_on_boards

SCHEMA = {
    "type": "object",
    "properties": {
        "lesson": {"type": "string", "description": "Under 9 words: the habit to build, e.g. 'Look for the cut before taking small captures'"},
        "text": {"type": "string", "description": "The explanation, 40 to 90 words, no statistics"},
        "best_len": {"type": "integer", "description": "How many moves of best_line to number on the left board (1 to 8)"},
        "punish_len": {"type": "integer", "description": "How many moves of punish_line to number on the right board (0 to 8)"},
        "extra_marks": {"type": "array", "items": {"type": "string"}, "description": "Every other coordinate the text names"},
        "shade": {"type": "boolean", "description": "Shade territory_map_flips on the right board (when the text refers to that area)"},
        "group_stones": {"type": "array", "items": {"type": "string"},
                         "description": "One stone of each group the text talks about; the boards outline each whole group"},
    },
    "required": ["lesson", "text", "best_len", "punish_len", "extra_marks", "shade", "group_stones"],
}

RULES = """You are a patient Go teacher writing for {level} player (call them "you"). Explain ONE of their costly moves.

Use ONLY the facts given in the JSON below. Never invent a variation, a group's status, a count of points or a reason
that the facts don't state. If the facts don't show why the move lost points, say so plainly, as one example below does.

How the facts work:
- best_line: KataGo's best line from the position, first move = KataGo's move. It is drawn on the LEFT board,
  numbered 1, 2, 3 ... up to best_len. "captures" lists stones a move removes.
- punish_line: after the player's move, the opponent's best line, drawn on the RIGHT board numbered from 1 up to punish_len.
- groups_that_swung_after_your_move: chains whose expected owner (KataGo territory map, -1 dead .. +1 alive, from the
  chain's own side) changed between before and after the player's move. owner_before assumes best play.
- territory_map_flips: points whose expected owner changed after the player's move ("became_theirs" / "became_yours").
- short_of_liberties_before: chains with 1-2 liberties near the action. findings_*: exact Kifu-Sensei board checks.
- human_at_your_level: probability that a player of this level plays each move (human-style model). candidates_200_visits: other moves KataGo
  checked, with the score lead for the player after each.
- best_line_purposes / punish_line_purposes: for each numbered move of the two lines, what it verifiably does on the
  board (atari, capture, connection, extension, liberties, and "protects the cutting point at X").
- confirmed_loss_200_visits: how costly the move was. Use it to judge how serious the mistake is; don't quote it.
- your_move_purposes / your_move_captures: what the player's own move verifiably does on the board.
- their_last_move: the opponent's move just before. When was_a_big_mistake is true, the opponent had just slipped:
  start the note with that (name the move and list it in extra_marks), then say the better move is how to punish it.
- where: the part of the board each key point is in. Use these words when you say where something is.

Writing rules:
- 40 to 90 words. Write like a friendly teacher talking over the board, in short plain sentences, not a report.
  No jargon such a player wouldn't know (atari, ladder, cut, eye, empty triangle are fine).
- NO numbers or statistics: no point counts, no percentages, no win chances, no "20k players" odds, no visit counts,
  no "KataGo expects". The only digits allowed are coordinates and the move numbers of the drawn lines.
  Say "a big group", "the whole corner", "a small mistake", "an easy move to miss" instead.
- When you name a move from a drawn line, write "N at X" where N is its number on that board (e.g. "1 at J16",
  "2 at H17"); for the right board say "(second board)". Every "N at X" must match the line exactly.
- Every coordinate you write must be on a board: your move, KataGo's move, a numbered move, a shaded point (only if
  shade is true), or listed in extra_marks (which draws a blue triangle). List them in extra_marks if unsure.
  Name only the few points the story needs.
- Whenever the text talks about a group or a set of stones ("your top group", "the three white stones", "the
  shaded group"), put one stone of each such group in group_stones (a stone on the board before the move, or a
  numbered move). Every board outlines the whole group with a red halo, so the reader can see which group you mean.
  Leave group_stones empty only if the text talks about no group.
- Never mention KataGo, the engine, an AI or a "territory map", and don't hedge with "expects", "prefers" or
  "thinks". State the result as plain fact: "after L11, White gets the shaded points", "the better move is 1 at L7".
- For every numbered move you mention, say what it is for, taken from best_line_purposes / punish_line_purposes
  (e.g. "1 at L7 puts the three white stones in atari. White runs with 2 at M6, and 3 at O10 protects the cutting
  point at O9"). Only mention numbered moves that matter to the story, and set best_len / punish_len to the last
  one you mention. If a move's purposes are empty, don't mention it, and don't invent a purpose.
- Every claim about what a move does must be in its purposes (or captures): only say a move puts stones in atari,
  captures, cuts, connects or starts a ladder when its purposes say so, and name only the stones they name. A move
  whose purposes are empty is simply the bigger or more urgent move: say that, and nothing about what it does.
- Get the colours right: the board shows X for Black and O for White. Never call a stone Black's or White's, yours or
  theirs, unless it is.
- "After <your move>, <opponent> plays ..." and "(second board)" are only for punish_line, starting with its 1.
  Number the two boards' moves in separate sentences.
- Only say "shaded" when you set shade to true.
- Say what the player's move did, what the better move does instead, and what went wrong. End with the habit to build
  only if the facts support it: the habit and the lesson must be about this position (don't borrow one from the
  examples), so never mention captures, cuts or ladders there unless a move in the facts does that.
"""


_VOICE = Path(__file__).parent / "prompts" / "voice.md"
if _VOICE.exists():   # the house voice guide; the rules above win
    RULES += ("\nVoice (the rules above win where they differ):\n" + _VOICE.read_text().split("\n", 1)[1])


COORD = re.compile(r"\b[A-HJ-T](?:1[0-9]|[1-9])\b")
MOVE_NO = re.compile(r"\b\d{1,2} at\b")
STAT = re.compile(r"\d[\d.,]*\s*(?:%|percent|points?|pts)?|%|\bpercent\b", re.I)


GROUP_WORD = re.compile(r"\bgroups?\b", re.I)
ENGINE_TALK = re.compile(r"\b(?:KataGo|engine|AI|territory map|expects?|prefers?)\b", re.I)


FIELD_NAMES = re.compile(r"\b(?:extra_marks|group_stones|best_len|punish_len|best_line|punish_line|\w+_purposes|"
                         r"their_last_move|was_a_big_mistake|territory_map_flips|weak_group|moment_type)\b")


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z']+", text.lower())


def copied_lessons(text: str, n: int = 5) -> list[str]:
    """Example lessons (prompts/coach_examples.json) that the text repeats five words in a row of: a habit borrowed
    from another position."""
    words = _words(text)
    have = {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}
    out = []
    for e in _EXAMPLES:
        ew = _words(e["lesson"])
        if any(tuple(ew[i:i + n]) in have for i in range(len(ew) - n + 1)):
            out.append(e["lesson"])
    return out


def stray_numbers(text: str) -> list[str]:
    """Numbers in the text that aren't a coordinate or a drawn-line move number ("1 at J16")."""
    rest = MOVE_NO.sub(" ", COORD.sub(" ", text))
    return [m.group(0).strip() for m in STAT.finditer(rest)]


_EXAMPLES = json.loads((Path(__file__).parent / "prompts" / "coach_examples.json").read_text())

STYLE_VERSION = hashlib.sha1(
    (RULES + (Path(__file__).parent / "prompts" / "coach_examples.json").read_text()).encode()).hexdigest()[:8]


def level_words(rank: str | None) -> str:
    """The player's level as the prompts say it: "a 14 kyu", "a 2 dan", or "a beginner" when unknown.

    The rank is the SGF's, or the one estimated from the moves (strength.py), so the notes are pitched at the level
    the player actually showed instead of one fixed level."""
    from .ingest import parse_rank
    r = parse_rank(rank)
    if not r:
        return "a beginner"
    n, kind = r[:-1], r[-1]
    article = "an" if n in ("8", "11", "18") else "a"
    return f"{article} {n} {'kyu' if kind == 'k' else 'dan' if kind == 'd' else 'professional dan'}"


def plain_level(rank: str | None) -> bool:
    """Players weaker than 15 kyu get plain words: no sente/gote, no talk of risk (simpler words for beginners)."""
    from .ingest import rank_to_number
    n = rank_to_number(rank) if rank else None
    return n is None or n < -14


def facts_hash(f: dict[str, Any], rules: str = RULES) -> str:
    keep = {k: f[k] for k in ("your_move", "best_move", "best_line", "punish_line", "confirmed_loss_200_visits")}
    keep["their_last_move"] = f.get("their_last_move")
    keep["style"] = STYLE_VERSION   # changing the writing rules rewrites the notes
    if rules is not RULES:
        keep["rules"] = hashlib.sha1(rules.encode()).hexdigest()[:8]
    return hashlib.sha1(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:12]


def prompt_for(fact: dict[str, Any], examples: list[dict[str, Any]], feedback: str | None = None,
               rules: str = RULES) -> str:
    ex = "\n\n".join(f"Example ({e['lesson']}):\n{e['text']}" for e in examples[:4])
    view = {k: v for k, v in fact.items() if k not in ("game_id",)}
    p = (f"{rules.replace('{level}', level_words(fact.get('player_rank')))}\nExamples of the style the player liked (for other positions; don't reuse their facts):\n\n{ex}\n\n"
         f"Board before the move (X = Black, O = White; the player is {'Black' if fact['you'] == 'B' else 'White'}):\n"
         f"{fact['board']}\n\nFacts:\n{json.dumps(view, ensure_ascii=False)}\n\nReturn the JSON object only.")
    if feedback:
        p += f"\n\nYour previous answer failed these checks, fix them: {feedback}"
    return p


def validate(note: dict[str, Any], fact: dict[str, Any]) -> list[str]:
    errs = []
    for k in SCHEMA["required"]:
        if k not in note:
            errs.append(f"missing field {k}")
    if errs:
        return errs
    if not 1 <= note["best_len"] <= len(fact["best_line"]):
        errs.append(f"best_len must be 1..{len(fact['best_line'])}")
    if not 0 <= note["punish_len"] <= len(fact["punish_line"]):
        errs.append(f"punish_len must be 0..{len(fact['punish_line'])}")
    words = len(note["text"].split())
    if not 30 <= words <= 110:
        errs.append(f"text is {words} words; keep it 40 to 90")
    engine = ENGINE_TALK.findall(note["text"])
    if engine:
        errs.append("don't mention the engine or hedge with expects/prefers; state results as fact: " + ", ".join(engine))
    stats = stray_numbers(note["text"])
    if stats:
        errs.append("no statistics or numbers apart from coordinates and 'N at X' moves; remove: " + ", ".join(stats))
    if GROUP_WORD.search(note["text"]) and not note.get("group_stones"):
        errs.append("the text talks about a group: put one stone of each group it means in group_stones")
    bad_g = [v for v in note.get("group_stones", []) if v not in stones_on_boards(note, fact)]
    if bad_g:
        errs.append("group_stones must be stones on the board or numbered moves; not: " + ", ".join(bad_g))
    banned = [w for w in fact.get("words_not_to_use", []) if re.search(rf"\b{re.escape(w)}", note["text"], re.I)]
    if banned:
        errs.append("this player is a beginner: don't use these words, say it plainly: " + ", ".join(banned))
    miss = check_note(note, fact)
    if miss:
        errs.append("coordinates not on any board (add to extra_marks or a line): " + ", ".join(miss))
    bad = check_numbers(note, fact)
    if bad:
        errs.append("numbered moves that don't match the drawn lines: " + ", ".join(bad))
    errs += claim_errors(note, fact)
    borrowed = grounded(note["lesson"], fact)
    if borrowed:
        errs.append("the lesson is about something no move here does (" + ", ".join(borrowed) +
                    "): replace it with a different short habit, under 9 words, that this position teaches")
    fields = FIELD_NAMES.findall(note["text"])
    if fields:
        errs.append("the text names fields of the facts (" + ", ".join(sorted(set(fields))) + "): write for the "
                    "player, and put marks in extra_marks only")
    copied = copied_lessons(note["text"] + " " + note["lesson"])
    if copied:
        errs.append("the habit is copied from an example (" + "; ".join(copied) + "): write the one this position "
                    "teaches")
    last = fact.get("their_last_move") or {}
    if last.get("was_a_big_mistake") and not re.search(rf"\b{re.escape(last['move'])}\b", note["text"]):
        errs.append(f"the opponent's last move, {last['move']}, was a big mistake: say so first, and that the better "
                    "move punishes it (list it in extra_marks)")
    return errs


def write_notes(facts: list[dict[str, Any]], notes_path: Path, runner: Callable[[str], dict[str, Any]],
                author: str, tries: int = 3, log=print, rules: str = RULES) -> list[dict[str, Any]]:
    old = json.loads(notes_path.read_text()) if notes_path.exists() else []
    by_key = {(n["game_id"], n["move_number"]): n for n in old}
    examples = json.loads((Path(__file__).parent / "prompts" / "coach_examples.json").read_text())
    out = []
    try:
        for f in facts:
            key = (f["game_id"], f["move_number"])
            h = facts_hash(f, rules)
            n = by_key.get(key)
            # a plain note from the facts is only a stand-in: the writer gets another go whenever it runs
            if n and n.get("author") != TEMPLATE_AUTHOR and n.get("facts_hash") in (None, h) \
                    and not (malformed(n, f) or validate(n, f)):
                out.append({**n, "facts_hash": h})
                continue
            feedback, note, failed = None, None, []
            for _ in range(tries):
                cand = repair(runner(prompt_for(f, examples, feedback, rules)), f)
                errs = malformed(cand, f) or validate(cand, f)
                if not errs:
                    note = cand
                    break
                feedback = "; ".join(errs)
                failed.append(feedback)
            if failed:
                for i, why in enumerate(failed, 1):
                    log(f"  move {f['move_number']} ({f['game_id']}): try {i} failed: {why}")
            if note is None:
                plain = template_note(f)
                if plain is None:
                    log(f"  move {f['move_number']} ({f['game_id']}): no explanation passed the checks ({feedback}); "
                        "skipped")
                    continue
                log(f"  move {f['move_number']} ({f['game_id']}): no explanation passed the checks ({feedback}); "
                    "using the plain note made from the facts")
                out.append({"game_id": f["game_id"], "move_number": f["move_number"], **plain, "facts_hash": h,
                            "author": TEMPLATE_AUTHOR})
                continue
            log(f"  move {f['move_number']} ({f['game_id']}): written")
            out.append({"game_id": f["game_id"], "move_number": f["move_number"], **note, "facts_hash": h, "author": author})
    except Exception:
        # the LLM went away part way: keep what was written, and the old notes not reached yet, then report it
        done = {(n["game_id"], n["move_number"]) for n in out}
        out += [n for k, n in by_key.items() if k not in done and k in {(f["game_id"], f["move_number"]) for f in facts}]
        notes_path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
        raise
    notes_path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return out


LESSON_MAX_WORDS = 12


def repair(note: Any, fact: dict[str, Any]) -> Any:
    """Fix what a model often gets wrong in the shape alone, so the checks can judge what the note says: a lesson that
    holds the whole explanation (moved to text when text is missing or short, then replaced by the moment's own
    habit)."""
    if not isinstance(note, dict) or not isinstance(note.get("lesson"), str):
        return note
    if len(note["lesson"].split()) <= LESSON_MAX_WORDS:
        return note
    out = dict(note)
    if not isinstance(out.get("text"), str) or len(out["text"].split()) < 30:
        out["text"] = out["lesson"]
    out["lesson"] = lesson_for(fact)
    return out
POINT = re.compile(r"^[A-HJ-T](1[0-9]|[1-9])$")


def malformed(note: dict[str, Any], fact: dict[str, Any]) -> list[str]:
    """What a model can get wrong in the answer's shape, despite the schema: checked before validate(), which assumes
    a well-formed note."""
    errs = []
    for k in ("lesson", "text"):
        if not isinstance(note.get(k), str):
            errs.append(f"{k} must be text")
    if isinstance(note.get("lesson"), str) and not 1 <= len(note["lesson"].split()) <= LESSON_MAX_WORDS:
        errs.append(f"lesson is {len(note['lesson'].split())} words: one short habit, under {LESSON_MAX_WORDS} words; "
                    "the explanation goes in text")
    for k, line in (("best_len", "best_line"), ("punish_len", "punish_line")):
        v = note.get(k)
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= len(fact[line]):
            errs.append(f"{k} must be a whole number from 0 to {len(fact[line])}")
    for k in ("extra_marks", "group_stones"):
        v = note.get(k, [])
        if not isinstance(v, list):
            errs.append(f"{k} must be a list of points")
            continue
        bad = [p for p in v if not isinstance(p, str) or not POINT.match(p)
               or int(p[1:]) > fact["size"] or COLS.index(p[0]) >= fact["size"]]
        if bad:
            errs.append(f"{k} must hold board points like D4 only, not: " + ", ".join(map(str, bad)))
    return errs


# ---------- a plain note made from the facts, when the writer can't produce one that passes ----------------------

TEMPLATE_AUTHOR = "plain note from the facts"

LESSONS = {
    "answered": "Ask 'do I have to answer?' before you reply",
    "ignored": "Answer a threat before you play elsewhere",
    "gote": "Look for a move your opponent has to answer",
    "left_weak": "Make your weak group safe first",
    "missed_attack": "Attack a weak group when you can",
    "overcautious": "Don't defend a group that is already safe",
    "capture": "Look for captures first",
    "atari": "Look for a move that puts stones in atari",
    "cut": "Look for cuts before other moves",
    "connect": "Connect your stones before playing elsewhere",
}
DEFAULT_LESSON = "Look for the biggest move on the board"
GROUP_SENTENCE = {
    "left_weak": "Your group at {group} was weak.",
    "missed_attack": "{opp}'s group at {group} was weak.",
    "overcautious": "Your group at {group} was already safe.",
}


def lesson_for(fact: dict[str, Any], kind: str | None = None) -> str:
    """The habit a moment teaches, from what kind of moment it is or what the better move does."""
    if kind is None:
        purposes = {p["n"]: p for p in fact.get("best_line_purposes") or []}
        kind = _does((purposes.get(1) or {}).get("does", []), fact["you"], fact["you"])[1]
    return LESSONS.get(fact.get("moment_type") or "") or LESSONS.get(kind or "") or DEFAULT_LESSON


def _nearest(pts: list[str], at: str | None) -> str:
    """The point of `pts` closest to the move `at`: the stone a reader looks for next to the move."""
    from .claims import COORD, _xy
    if not at or not COORD.fullmatch(at):
        return pts[0]
    a = _xy(at)
    return min(pts, key=lambda v: max(abs(_xy(v)[0] - a[0]), abs(_xy(v)[1] - a[1])))


def _does(does: list[str], colour: str, you: str, at: str | None = None) -> tuple[str | None, str | None, list[str]]:
    """What a move does, in plain words, from its checked purposes: (phrase, kind, points the phrase names)."""
    from .claims import COORD
    mine = colour == you
    for d in does:
        if "removed at" in d:
            pts = COORD.findall(d.split("removed at", 1)[1])
            return f"captures {_list(pts)}", "capture", pts
    for d in does:
        if "down to 1 liberty" in d or "put on 1 liberty" in d:
            pts = COORD.findall(d)
            if len(pts) == 1:
                return f"puts {pts[0]} in atari", "atari", pts
            near = _nearest(pts, at)
            return f"puts the {_colour('W' if colour == 'B' else 'B')} stones at {near} in atari", "atari", [near]
    for d in does:
        if "sits between" in d and ":" in d:
            chains = [COORD.findall(c) for c in d.split(":", 1)[1].split(", ")]
            firsts = [_nearest(c, at) for c in chains if c][:2]
            if len(firsts) == 2:
                return f"cuts {firsts[0]} off from {firsts[1]}", "cut", firsts
    for d in does:
        if "joins" in d and "previously separate" in d:
            return f"connects {'your' if mine else 'their'} stones", "connect", []
    for d in does:
        if "protects the cutting point" in d:
            pts = COORD.findall(d.split("cutting point", 1)[1].split(":")[0])
            return f"protects the cut at {_list(pts)}", "connect", pts
    return None, None, []


def _list(pts: list[str]) -> str:
    pts = list(dict.fromkeys(pts))[:3]
    return pts[0] if len(pts) == 1 else ", ".join(pts[:-1]) + " and " + pts[-1]


def _colour(c: str) -> str:
    return "Black" if c == "B" else "White"


def template_note(fact: dict[str, Any]) -> dict[str, Any] | None:
    """A short, plain note built only from the checked facts, for a moment the writer couldn't explain: what the
    opponent's slip was (if any), what the better move does, and what happens after the move played. Returns None if
    even this doesn't pass the checks."""
    you, opp = fact["you"], "W" if fact["you"] == "B" else "B"
    marks: list[str] = []
    out: list[str] = []
    last = fact.get("their_last_move") or {}
    kind_of_moment = fact.get("moment_type") or ""
    if last.get("was_a_big_mistake"):
        if kind_of_moment == "answered":
            out.append(f"{_colour(opp)}'s last move at {last['move']} was a mistake, but it didn't need an answer.")
        else:
            out.append(f"{_colour(opp)}'s last move at {last['move']} was a mistake, and this was the moment to "
                       "punish it.")
        marks.append(last["move"])
    group = (fact.get("weak_group") or {}).get("stones") or []
    if group and kind_of_moment in GROUP_SENTENCE:
        out.append(GROUP_SENTENCE[kind_of_moment].format(group=group[0], opp=_colour(opp)))
    purposes = {p["n"]: p for p in fact.get("best_line_purposes") or []}
    best_phrase, kind, pts = _does((purposes.get(1) or {}).get("does", []), you, you, fact["best_move"])
    marks += pts
    played_phrase, _, ppts = _does(fact.get("your_move_purposes") or [], you, you, fact["your_move"])
    if played_phrase:
        out.append(f"You played {fact['your_move']}, which {played_phrase}.")
        marks += ppts
    else:
        out.append(f"You played {fact['your_move']}.")
    where = (fact.get("where") or {}).get(fact["best_move"])
    if best_phrase:
        out.append(f"The better move is 1 at {fact['best_move']}: it {best_phrase}.")
    elif where:
        on = "on" if where.endswith("side") else "in"
        out.append(f"The better move is 1 at {fact['best_move']} {on} {where}, the bigger move here.")
    else:
        out.append(f"The better move is 1 at {fact['best_move']}, the bigger move here.")
    punish_len = 0
    if fact.get("punish_line"):
        first = fact["punish_line"][0]
        pp = {p["n"]: p for p in fact.get("punish_line_purposes") or []}
        ph, _, qpts = _does((pp.get(1) or {}).get("does", []), first["color"], you, first["move"])
        marks += qpts
        out.append(f"After {fact['your_move']}, {_colour(first['color'])} plays 1 at {first['move']} (second board)"
                   + (f", which {ph}." if ph else " and gets the next big point."))
        punish_len = 1
    lesson = lesson_for(fact, kind)
    out.append(f"{lesson}.")
    text = " ".join(out)
    if len(text.split()) < 30:
        text += " Compare the two boards: the first shows the better move, the second what your move allowed."
    note = {"lesson": lesson, "text": text, "best_len": 1, "punish_len": punish_len,
            "extra_marks": sorted(set(marks) - {fact["your_move"], fact["best_move"]}), "shade": False,
            "group_stones": group[:1]}
    if malformed(note, fact) or validate(note, fact):
        return None
    return note


def fill_missing(facts_by: dict[int, dict[str, Any]], notes: dict[int, dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Every moment gets a note: where none was written (the writer failed, or wasn't asked because the move's loss
    didn't hold up on a deeper look), a plain note from the facts stands in."""
    out = dict(notes)
    for mv, f in facts_by.items():
        if mv not in out:
            t = template_note(f)
            if t:
                out[mv] = {"game_id": f["game_id"], "move_number": mv, **t, "author": TEMPLATE_AUTHOR}
    return out
