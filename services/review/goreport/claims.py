"""Check what a written note says against the board, sentence by sentence.

coach.py's checks make sure every point a note names is drawn, and every "N at X" is the Nth move of a drawn line.
They don't check what the note says about those points, so a note could pass while calling Black's stone White's,
saying a move puts stones in atari when it doesn't, or saying "the right side" about a move on the left. These checks
read the claims a note makes and test each one against the facts:

- whose stones: "Black's Q2", "the White chain at C12", "your stones at D4" must be that colour on the board;
- what a move does: atari, capture, cut, connect and ladder claims must be among the move's checked purposes
  (coach.line_purposes) or the captures of its line, and the stones a note puts "in atari" must be the ones left on
  one liberty;
- where: "the right side", "the upper left corner" must hold one of the points the sentence is about;
- which line: the numbered moves of one sentence come from one line, and "After X, White plays Y (second board)"
  must be the first move of the line after X;
- words a note may not use: "captured nothing" and the like.

Each check returns errors in words the writer can act on; coach_writer.validate sends them back as feedback.
"""

from __future__ import annotations

import re
from typing import Any

from .board import COLS
from .coach import board_from_ascii

POINT = r"[A-HJ-T](?:1[0-9]|[1-9])"
COORD = re.compile(rf"\b({POINT})\b")
NUMBERED = re.compile(rf"\b(\d{{1,2}}) at ({POINT})\b")
SECOND_BOARD = re.compile(r"\((?:on )?(?:the )?second board\)", re.I)
SENTENCES = re.compile(r"[^.!?]+[.!?]+[\"')\]]*|[^.!?]+$")

# "Black's Q2", "the White chain at C12", "White stones at D4 and E4", "your group at K10", "their stone at Q3"
COLOUR_CLAIM = re.compile(
    rf"\b(Black|White|your|their)(?:'s|’s)?\s+(?:(?:stone|stones|chain|chains|group|groups|wall)\s+)?(?:at\s+)?({POINT})\b",
    re.I)

CLAIMS = {
    "atari": re.compile(r"\batari\b", re.I),
    "capture": re.compile(r"\bcaptur(?:e|es|ed|ing)\b", re.I),
    "cut": re.compile(r"\bcut(?:s|ting)?\b(?!\s+point)", re.I),
    "connect": re.compile(r"\b(?:connect(?:s|ed|ing)?|join(?:s|ed|ing)?|link(?:s|ed|ing)?)\b", re.I),
    "ladder": re.compile(r"\bladders?\b", re.I),
}
CLAIM_WORDS = {"atari": "put stones in atari", "capture": "capture stones", "cut": "cut", "connect": "connect stones",
               "ladder": "start a ladder"}

NOTHING = re.compile(r"\b(?:captur(?:e|es|ed|ing)|tak(?:e|es|ing)|took)\s+nothing\b", re.I)

SIDES = r"(?:right|left|upper|lower|top|bottom)"
REGION = re.compile(rf"\b({SIDES})(?:[- ]({SIDES}))?\s+(side|corner|edge|half|area)\b", re.I)

TOWARD = re.compile(rf"\btowards?\s+(?:(?:Black|White|your|their)(?:'s|’s)?\s+)?(?:\w+\s+){{0,2}}?({POINT})\b", re.I)
NEAR = 6   # lines: a move "toward" a stone is this close to it
SHADED = re.compile(r"\bshad(?:ed|ing)\b", re.I)

AFTER_PLAYS = re.compile(rf"\b(?:plays|answers|replies|comes in|jumps in)(?:\s+(?:with|at))?\s+({POINT})\b",
                         re.I)


def _xy(v: str) -> tuple[int, int]:
    """(column index from the left, row number from the bottom)."""
    return COLS.index(v[0]), int(v[1:])


def in_region(v: str, words: tuple[str, ...], size: int) -> bool:
    """Whether point `v` lies in the part of the board the words name ("right", "upper" ...): the outer two fifths on
    each side, generous enough for a side that runs into a corner, never the opposite half."""
    c, r = _xy(v)
    edge = size * 2 / 5
    tests = {"left": c < edge, "right": c >= size - edge, "upper": r > size - edge, "top": r > size - edge,
             "lower": r <= edge, "bottom": r <= edge}
    return all(tests[w] for w in words)


def _stones(fact: dict[str, Any]) -> dict[str, set[str]]:
    """Point -> the colours a note could mean by it: the stone on the board before the move, the move played, and
    the moves of the two lines."""
    out: dict[str, set[str]] = {}
    if fact.get("board"):
        b = board_from_ascii(fact["board"], fact["size"])
        for r in range(fact["size"]):
            for c in range(fact["size"]):
                if b.get(r, c):
                    out.setdefault(f"{COLS[c]}{r + 1}", set()).add(b.get(r, c).upper())
    out.setdefault(fact["your_move"], set()).add(_you(fact))
    for line in ("best_line", "punish_line"):
        for m in fact.get(line, []):
            out.setdefault(m["move"], set()).add(m["color"])
    return out


def _subject(fact: dict[str, Any], line: str | None, k: int) -> dict[str, Any]:
    """One move a sentence talks about: its point, colour, checked purposes and captures."""
    if line is None:
        return {"move": fact["your_move"], "color": _you(fact), "does": fact.get("your_move_purposes"),
                "captures": fact.get("your_move_captures") or []}
    m = fact[line][k]
    purposes = fact.get(f"{line}_purposes")
    does = None if purposes is None else next((p["does"] for p in purposes if p.get("n") == k + 1), [])
    return {"move": m["move"], "color": m["color"], "does": does, "captures": m.get("captures", [])}


def _you(fact: dict[str, Any]) -> str:
    return fact.get("you") or (fact["best_line"][0]["color"] if fact.get("best_line") else "B")


def _supports(claim: str, s: dict[str, Any]) -> bool:
    if s["does"] is None:
        return True   # no checked purposes for this move: nothing to hold the claim against
    does = " ".join(s["does"])
    colour = "Black" if s["color"] == "B" else "White"
    if claim == "atari":
        return "1 liberty" in does
    if claim == "capture":
        return bool(s["captures"]) or "removed at" in does
    if claim == "cut":
        return "sits between" in does or "cutting point" in does
    if claim == "connect":
        return "joins" in does or f"solidly next to {colour}" in does
    if claim == "ladder":
        return "caught in a ladder" in does
    return False


def _in_atari(s: dict[str, Any]) -> set[str]:
    """Stones a move leaves on one liberty, as its purposes name them."""
    out: set[str] = set()
    for d in s["does"] or []:
        if "down to 1 liberty" in d or "put on 1 liberty" in d:
            out |= set(COORD.findall(d))
    return out


def _evidence(fact: dict[str, Any]) -> list[dict[str, Any]]:
    """Every move the note could be talking about: the move played and the shown moves of both lines."""
    out = [_subject(fact, None, 0)]
    for line in ("best_line", "punish_line"):
        out += [_subject(fact, line, k) for k in range(len(fact.get(line, [])))]
    return out


def grounded(text: str, fact: dict[str, Any]) -> list[str]:
    """Claim words (capture, ladder, cut, atari, connect) that no move in the facts backs up: a habit or lesson that
    talks about captures when nothing was captured is borrowed from another position."""
    ev = _evidence(fact)
    return [CLAIM_WORDS[c] for c, rx in CLAIMS.items() if rx.search(text) and not any(_supports(c, s) for s in ev)]


def claim_errors(note: dict[str, Any], fact: dict[str, Any]) -> list[str]:
    size = fact["size"]
    lines = {"best_line": fact["best_line"][:note.get("best_len", 0)],
             "punish_line": fact["punish_line"][:note.get("punish_len", 0)]}
    stones = _stones(fact)
    errs: list[str] = []
    flips = fact.get("territory_map_flips") or {}
    if SHADED.search(note["text"]) and not (note.get("shade") and any(flips.values())):
        errs.append('the text talks about shaded points or stones, but nothing is shaded: set shade, or leave '
                    '"shaded" out')
    previous: list[dict[str, Any]] = []
    for raw in SENTENCES.findall(note["text"]):
        sentence = raw.strip()
        if not sentence:
            continue
        second = bool(SECOND_BOARD.search(sentence))

        if NOTHING.search(sentence):
            errs.append(f'"{NOTHING.search(sentence).group(0)}": say what the move did, not what it didn\'t')

        # which line each numbered move is on; one sentence's numbered moves come from one line
        subjects: list[dict[str, Any]] = []
        fits: set[str] | None = None
        for num, v in NUMBERED.findall(sentence):
            k = int(num) - 1
            here = {ln for ln, moves in lines.items() if k < len(moves) and moves[k]["move"] == v}
            if second:
                here &= {"punish_line"}
            if not here:
                continue   # check_numbers reports it
            fits = here if fits is None else fits & here
            subjects += [_subject(fact, ln, k) for ln in here]
        if fits is not None and not fits:
            refs = ", ".join(f"{n} at {v}" for n, v in NUMBERED.findall(sentence))
            errs.append(f'"{refs}" mixes the two boards in one sentence: number each board\'s moves from its own line')

        played_here = bool(re.search(rf"\b{re.escape(fact['your_move'])}\b", sentence))
        after = re.match(rf"After {re.escape(fact['your_move'])}\b", sentence, re.I)
        if after or second:
            for v in AFTER_PLAYS.findall(NUMBERED.sub(" ", sentence)):
                first = lines["punish_line"][0]["move"] if lines["punish_line"] else None
                if v != first and v != fact["your_move"]:
                    errs.append(f'"{v}" isn\'t what happens after {fact["your_move"]}: the second board starts with '
                                f'1 at {first}' if first else f'"{v}" isn\'t on the second board')
                elif v == first:
                    subjects.append(_subject(fact, "punish_line", 0))
        if not subjects and played_here and not after:
            subjects = [_subject(fact, None, 0)]
        if not subjects and re.match(r"(?:It|This|That)\b", sentence):
            subjects = previous

        # whose stones
        for who, v in COLOUR_CLAIM.findall(sentence):
            w = who.lower()
            colour = {"black": "B", "white": "W", "your": _you(fact),
                      "their": "W" if _you(fact) == "B" else "B"}[w]
            if v in stones and colour not in stones[v]:
                actual = "/".join("Black" if c == "B" else "White" for c in sorted(stones[v]))
                errs.append(f'"{who} {v}": the stone at {v} is {actual}')

        # what the moves do
        for claim, rx in CLAIMS.items():
            if not rx.search(sentence):
                continue
            if not subjects:
                missing = grounded(sentence, fact)
                if CLAIM_WORDS[claim] in missing:
                    errs.append(f'no move here can {CLAIM_WORDS[claim]}; leave "{rx.search(sentence).group(0)}" out')
                continue
            if not any(_supports(claim, s) for s in subjects):
                names = " or ".join(sorted({s["move"] for s in subjects}))
                errs.append(f"{names} doesn't {CLAIM_WORDS[claim]} (its purposes don't say so): "
                            f'"{rx.search(sentence).group(0)}" is wrong here')
            elif claim == "atari" and all(s["does"] is not None for s in subjects):
                left = set().union(*(_in_atari(s) for s in subjects))
                moves_named = ({s["move"] for s in subjects} | {fact["your_move"]}
                               | {v for _, v in NUMBERED.findall(sentence)} | set(AFTER_PLAYS.findall(sentence)))
                named = [v for v in COORD.findall(sentence) if v in stones and v not in moves_named]
                wrong = [v for v in named if v not in left]
                if wrong:
                    errs.append(f"{', '.join(wrong)} {'is' if len(wrong) == 1 else 'are'} not in atari after "
                                f"{' or '.join(sorted({s['move'] for s in subjects}))}; only {', '.join(sorted(left))}")

        # "extends toward R13": the move has to be near it
        for v in TOWARD.findall(sentence):
            near = [s["move"] for s in subjects if max(abs(_xy(s["move"])[0] - _xy(v)[0]),
                                                       abs(_xy(s["move"])[1] - _xy(v)[1])) <= NEAR]
            if subjects and not near:
                errs.append(f'"toward {v}": {" or ".join(sorted({s["move"] for s in subjects}))} is far from {v}')

        # where
        for m in REGION.finditer(sentence):
            words = tuple(w.lower() for w in m.groups()[:2] if w)
            points = set(COORD.findall(sentence)) | {s["move"] for s in subjects}
            if not points:
                points = {fact["your_move"], fact["best_move"]}
            if not any(in_region(v, words, size) for v in points):
                errs.append(f'"{m.group(0)}": {", ".join(sorted(points))} {"is" if len(points) == 1 else "are"} not '
                            f"there; say where the move is ({describe(sorted(points)[0], size)})")

        if subjects:
            previous = subjects
    return errs


def describe(v: str, size: int) -> str:
    """Plain words for where a point is: "the lower left corner", "the right side", "the center"."""
    c, r = _xy(v)
    third = size / 3
    col = "left" if c < third else "right" if c >= size - third else None
    row = "lower" if r <= third else "upper" if r > size - third else None
    if col and row:
        return f"the {row} {col} corner"
    if col:
        return f"the {col} side"
    if row:
        return f"the {'bottom' if row == 'lower' else 'top'} side"
    return "the center"
