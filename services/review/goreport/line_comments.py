"""A short comment on every move of a moment's two lines, for the share page's game tree.

Each moment shows two variations: the better line (from the position before the move played) and what the move played
allows (the opponent's best answer and what follows). The moment's own note explains the story; these comments go on
each move of the two lines, so stepping through a variation reads like a teacher talking over the board.

Written by the LLM (llm.py) from the same checked facts as the note, with the same checks: no statistics, no engine
talk, and only points the board shows. Cached in data/derived/line_comments/<game_id>.json by move number and the
facts' hash, like the notes.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Callable

from .coach import check_numbers, coords_in, stones_on_boards
from .coach_writer import ENGINE_TALK, level_words, stray_numbers

def schema_for(n_better: int, n_after: int) -> dict[str, Any]:
    """The answer's shape, with exactly one comment per move of each line."""
    def line(n, what):
        return {"type": "array", "items": {"type": "string"}, "minItems": n, "maxItems": n,
                "description": f"Exactly {n} comments, one for each move of {what}, in order"}
    return {"type": "object", "properties": {"better": line(n_better, "better_line"), "after": line(n_after, "after_line")},
            "required": ["better", "after"]}

RULES = """You are a patient Go teacher writing for {level} player (call them "you"). The player made a costly move,
and a teacher's note already explains it (below). Now write one short comment for EACH move of two lines, shown one
move at a time on the board:
- better_line: what the player should have played instead, then the best replies. Move 1 is the better move.
- after_line: what the player's move allows: the opponent's best answer, then the best play after it.

Use ONLY the facts given. Each move lists who plays it ("by": you or your opponent, and the colour) and what it
verifiably does ("does"). For each move:
- Say who plays it and where, then what matters about it: an atari, a capture, a connection, a cut, protecting a
  cutting point, saving or attacking a group. Say it the way a teacher would, in your own words; never copy the
  "does" phrases, and leave out ones that only say which stones it touches ("played directly against", "reaches
  around", "solidly next to") unless that is the point.
- If nothing in "does" matters, keep it to a few words ("White answers at A14."). Don't invent a reason.
- Use the note to tie the line to the story: the first move of better_line says why it is better than the move
  played; the last move of each line may say what the line shows.
- Write "you" for the player's moves and "your opponent" or the colour for the other side's.
- Don't guess intentions or judge: no "trying to", "takes control", "the initiative", "a good move", "a strong
  move", "a big move", unless "does" or the note says so.

Writing rules:
- 3 to 30 words each, short plain sentences.
- NO numbers or statistics: no point counts, percentages or win chances. The only digits allowed are coordinates.
- Name only points on the board: the moves of the two lines, the move played, and stones already on the board.
- Never mention KataGo, the engine or an AI, and don't hedge with "expects" or "prefers".
- Return exactly as many comments as each line has moves.
"""

_VOICE = Path(__file__).parent / "prompts" / "voice.md"
if _VOICE.exists():   # the same house voice as the notes; the rules above win
    RULES += ("\nVoice (the rules above win where they differ):\n" + _VOICE.read_text().split("\n", 1)[1])

MIN_WORDS, MAX_WORDS = 3, 45
GUESSING = re.compile(r"\btrying to\b|\btakes? control\b|\binitiative\b|\b(?:good|strong|big|great) move\b", re.I)
# Kifu-Sensei's contact phrases: true, but they read like a machine and say nothing about why the move matters
MECHANICAL = re.compile(r"\breach(?:es|ing)? around\b|\bdirectly (?:against|challeng\w*|attack\w*)\b|"
                        r"\bsolidly next to\b|\bis played\b|\bdoes nothing\b", re.I)


def _line(moves: list[dict[str, Any]], purposes: list[dict[str, Any]] | None, first: str, you: str) -> list[dict]:
    # contact-only facts ("played directly against") say nothing a reader needs, and the model copies them word
    # for word, so it never sees them
    does = {p.get("n"): [d for d in p.get("does", []) if not MECHANICAL.search(d)] for p in (purposes or [])}
    out, color = [], first
    for i, m in enumerate(moves, 1):
        out.append({"n": i, "point": m["move"], "by": f"{'you' if color == you else 'your opponent'} "
                                                         f"({'Black' if color == 'B' else 'White'})",
                    "captures": m.get("captures", []), "does": does.get(i, [])})
        color = "W" if color == "B" else "B"
    return out


def line_facts(f: dict[str, Any], note: dict[str, Any]) -> dict[str, Any]:
    """What the writer sees: the two lines as far as the note shows them, each move with who plays it and what it
    verifiably does."""
    bl, pl = note["best_len"], note["punish_len"]
    you, opp = f["you"], ("W" if f["you"] == "B" else "B")
    return {
        "you": you, "player_rank": f.get("player_rank"), "size": f["size"], "board": f["board"],
        "move_played": f["your_move"], "better_move": f["best_move"],
        "note": note["text"],
        "better_line": _line(f["best_line"][:bl], f.get("best_line_purposes"), you, you),
        "after_line": _line(f["punish_line"][:pl], f.get("punish_line_purposes"), opp, you),
    }


def facts_hash(lf: dict[str, Any]) -> str:
    keep = {k: lf[k] for k in ("move_played", "better_move", "note", "better_line", "after_line")}
    keep["rules"] = hashlib.sha1(RULES.encode()).hexdigest()[:8]
    return hashlib.sha1(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:12]


def prompt_for(lf: dict[str, Any], feedback: str | None = None) -> str:
    view = {k: v for k, v in lf.items() if k not in ("board", "player_rank")}
    p = (f"{RULES.replace('{level}', level_words(lf.get('player_rank')))}\n"
         f"Board before the move played (X = Black, O = White; the player is {'Black' if lf['you'] == 'B' else 'White'}):\n"
         f"{lf['board']}\n\nFacts:\n{json.dumps(view, ensure_ascii=False)}\n\nReturn the JSON object only.")
    if feedback:
        p += f"\n\nYour previous answer failed these checks, fix them: {feedback}"
    return p


def validate(answer: dict[str, Any], lf: dict[str, Any], f: dict[str, Any], note: dict[str, Any]) -> list[str]:
    errs = []
    for key, line in (("better", "better_line"), ("after", "after_line")):
        got = answer.get(key)
        if not isinstance(got, list) or not all(isinstance(c, str) for c in got):
            errs.append(f"{key} must be a list of comments")
            continue
        if len(got) != len(lf[line]):
            errs.append(f"{key} needs exactly {len(lf[line])} comments, one per move of {line}; got {len(got)}")
    if errs:
        return errs
    shown = stones_on_boards(note, f) | {f["best_move"]} | set(note.get("extra_marks", []))
    for line in ("better_line", "after_line"):   # points a move's own facts name, e.g. the cutting point it protects
        for m in lf[line]:
            shown |= set(coords_in(" ".join(m["does"]), f["size"]))
    for key in ("better", "after"):
        for i, text in enumerate(answer[key], 1):
            where = f"{key} comment {i}"
            words = len(text.split())
            if not MIN_WORDS <= words <= MAX_WORDS:
                errs.append(f"{where} is {words} words; keep it 3 to 30")
            guess = GUESSING.findall(text)
            if guess:
                errs.append(f"{where}: don't guess intentions or judge the move; remove: " + ", ".join(guess))
            mech = MECHANICAL.findall(text)
            if mech:
                errs.append(f"{where}: say why the move matters in plain words, or just who plays where; "
                            "drop: " + ", ".join(mech))
            if ENGINE_TALK.search(text):
                errs.append(f"{where}: don't mention the engine or hedge with expects/prefers")
            stats = stray_numbers(text)
            if stats:
                errs.append(f"{where}: no numbers apart from coordinates; remove: " + ", ".join(stats))
            off = [v for v in coords_in(text, f["size"]) if v not in shown]
            if off:
                errs.append(f"{where} names points not on the board: " + ", ".join(off))
            bad = check_numbers({"text": text, **note}, f)
            if bad:
                errs.append(f"{where}: numbered moves that don't match the lines: " + ", ".join(bad))
    return errs


Runner = Callable[[str], dict[str, Any]]


def write_comments(items: list[tuple[dict[str, Any], dict[str, Any]]], path: Path,
                   make_runner: Callable[[dict[str, Any]], Runner] | None, author: str, tries: int = 3,
                   log=print) -> dict[int, dict[str, Any]]:
    """Comments for each (facts, note) pair, keyed by move number: cached ones whose facts haven't changed, and new
    ones written by the runner `make_runner(schema)` gives (None: cached only). A pair whose comments fail the checks
    every try is left out."""
    old = {c["move_number"]: c for c in (json.loads(path.read_text()) if path.exists() else [])}
    out: dict[int, dict[str, Any]] = {}
    try:
        for f, note in items:
            mv = f["move_number"]
            lf = line_facts(f, note)
            h = facts_hash(lf)
            c = old.get(mv)
            if c and c.get("facts_hash") == h and not validate(c, lf, f, note):
                out[mv] = c
                continue
            if make_runner is None:
                continue
            runner = make_runner(schema_for(len(lf["better_line"]), len(lf["after_line"])))
            feedback, got = None, None
            for _ in range(tries):
                cand = runner(prompt_for(lf, feedback))
                errs = validate(cand, lf, f, note)
                if not errs:
                    got = cand
                    break
                feedback = "; ".join(errs)
            if got is None:
                log(f"  move {mv}: no line comments passed the checks ({feedback}); skipped")
                continue
            out[mv] = {"move_number": mv, "better": got["better"], "after": got["after"], "facts_hash": h,
                       "author": author}
    finally:
        # keep what was written even when the LLM goes away part way, plus old comments not reached this time
        keep = {**{k: v for k, v in old.items() if k not in out}, **out}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sorted(keep.values(), key=lambda c: c["move_number"]), ensure_ascii=False, indent=1))
    return out


def attach(moments: list[dict[str, Any]], facts: dict[int, dict[str, Any]], notes: dict[int, dict[str, Any]],
           data: Path, game: dict[str, Any], cfg: dict[str, Any], write: bool) -> None:
    """Add `better_comments` and `after_comments` to each moment that shows a note, as far as they are written."""
    from . import llm

    items = [(facts[m["move_number"]], notes[m["move_number"]]) for m in moments
             if m.get("note") and m["move_number"] in facts and m["move_number"] in notes]
    if not items:
        return
    path = data / "derived" / "line_comments" / f"{game['game_id']}.json"
    make_runner = (lambda schema: llm.runner(cfg, schema=schema)) if write else None
    try:
        got = write_comments(items, path, make_runner, llm.author(cfg))
    except Exception as e:  # noqa: BLE001
        print(f"  couldn't write line comments ({e}); showing the ones already cached")
        got = write_comments(items, path, None, llm.author(cfg))
    for m in moments:
        c = got.get(m["move_number"])
        if c:
            m["better_comments"] = c["better"]
            m["after_comments"] = c["after"]

