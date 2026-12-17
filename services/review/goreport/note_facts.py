"""Numbered fact sentences for a note: the code writes every coordinate and every claim, the model only picks and joins.

A small local model given the raw facts retypes coordinates and paraphrases what moves do, and that is where most of
its notes went wrong: points that aren't on the board, "connects" or "your group" where nothing connects or no group
is meant. Here each fact is already a finished sentence, in plain words, built from the checked facts (coach.py,
safety_notes.py, sente_notes.py): what the opponent's last move was, what your move does, what the better move and the
line after your move do, which groups swing, what gets shaded. The model writes a plan such as
"[1] [3] That looks safe, but it is slow. [5] [8]", and `assemble` puts the exact sentences in, then works out from
the facts used which moves to number, which points to mark, which groups to outline and whether to shade.

Each fact: {"id", "text", "marks" (points to mark), "best" / "punish" (how far that line must be numbered),
"groups" (one stone per group to outline), "shade", "must" (the note has to use it)}.
"""

from __future__ import annotations

import re
from typing import Any

from .claims import COORD, _xy, describe

CHAIN = r"[A-HJ-T](?:1[0-9]|[1-9])(?:/[A-HJ-T](?:1[0-9]|[1-9]))*"
LINE_MOVES = 6   # numbered moves offered from each line; longer lines are hard to follow on a phone
FAR = 5          # lines: a line move this far from the move before it is "elsewhere"
MARKER = re.compile(r"\[\s*(?:facts?\s*)?(\d{1,2}(?:\s*(?:,|and)\s*\d{1,2})*)\s*\]", re.I)


def _colour(c: str) -> str:
    return "Black" if c == "B" else "White"


def _whose(c: str, you: str) -> str:
    return "your" if c == you else f"{_colour(c)}'s"


def _pts(chain: str) -> list[str]:
    return COORD.findall(chain)


def _nearest(pts: list[str], at: str | None) -> str:
    if not at or not COORD.fullmatch(at):
        return pts[0]
    a = _xy(at)
    return min(pts, key=lambda v: (max(abs(_xy(v)[0] - a[0]), abs(_xy(v)[1] - a[1])), v))


def _list(pts: list[str]) -> str:
    pts = list(dict.fromkeys(pts))[:3]
    return pts[0] if len(pts) == 1 else ", ".join(pts[:-1]) + " and " + pts[-1]


def _colour_of(word: str) -> str:
    return "B" if word == "Black" else "W"


def phrases(does: list[str], you: str, at: str | None) -> list[tuple[int, str, list[str]]]:
    """What a move does, as verb phrases ("cuts H16 off from J15"), from its checked purposes (coach.line_purposes):
    (priority, phrase, points it names). Lower priority first; purposes with no plain phrase are left out."""
    out: list[tuple[int, str, list[str]]] = []
    for d in does:
        if m := re.search(rf"(\d+) (Black|White) stones? removed at (.+)$", d):
            pts = _pts(m[3])
            out.append((0, f"captures {_list(pts)}", pts))
        elif m := re.search(rf"the (Black|White) chain at ({CHAIN}) is caught in a ladder and captured", d):
            p = _nearest(_pts(m[2]), at)
            out.append((1, f"catches {_whose(_colour_of(m[1]), you)} {p} in a ladder", [p]))
        elif m := re.search(rf"the (Black|White) chain at ({CHAIN}) is (?:down to|put on) 1 liberty", d):
            p = _nearest(_pts(m[2]), at)
            out.append((1, f"puts {_whose(_colour_of(m[1]), you)} {p} in atari", [p]))
        elif m := re.search(rf"sits between \d+ separate (Black|White) chains: (.+)$", d):
            chains = [_pts(c) for c in m[2].split(", ")]
            firsts = [_nearest(c, at) for c in chains if c][:2]
            if len(firsts) == 2:
                out.append((2, f"cuts {firsts[0]} off from {firsts[1]}", firsts))
        elif m := re.search(r"joins \d+ previously separate (Black|White) chains", d):
            out.append((3, f"connects {_whose(_colour_of(m[1]), you)} stones", []))
        elif m := re.search(rf"protects the cutting points? at ({CHAIN}(?:, {CHAIN})*):", d):
            pts = _pts(m[1])
            out.append((3, f"protects the cut at {_list(pts)}", pts))
        elif m := re.search(rf"(Black|White) stones at ({CHAIN}) leave ([A-HJ-T]\d+) as a tiger's mouth", d):
            out.append((4, f"makes a tiger's mouth at {m[3]}", [m[3]]))
        elif m := re.search(r"(Black|White) stones at (\S+) form an empty triangle", d):
            out.append((4, "makes an empty triangle", []))
        elif m := re.search(rf"reaches around (Black|White) ({CHAIN}) from", d):
            p = _nearest(_pts(m[2]), at)
            out.append((5, f"reaches around {_whose(_colour_of(m[1]), you)} {p}", [p]))
        elif m := re.search(rf"is played directly against (Black|White) ({CHAIN})", d):
            p = _nearest(_pts(m[2]), at)
            out.append((6, f"presses against {_whose(_colour_of(m[1]), you)} {p}", [p]))
        elif m := re.search(rf"is played solidly next to (Black|White) ({CHAIN})", d):
            p = _nearest(_pts(m[2]), at)
            out.append((7, f"sits solidly next to {_whose(_colour_of(m[1]), you)} {p}", [p]))
    seen, best = set(), []
    for pr, ph, pts in sorted(out, key=lambda t: t[0]):
        if ph not in seen:
            seen.add(ph)
            best.append((pr, ph, pts))
    return best


def _does(does: list[str], you: str, at: str, n: int = 2) -> tuple[str, list[str]]:
    """The move's `n` most telling phrases joined: ("cuts H16 off from J15 and protects the cut at H14", points).

    A phrase that only repeats another's point is dropped ("protects the cut at S3" makes "a tiger's mouth at S3"
    redundant, "catches A7 in a ladder" the atari on A7, and nothing presses against a stone it captures). After an
    atari the next phrase is its own sentence, so the stones it names aren't read as also being in atari."""
    got: list[tuple[int, str, list[str]]] = []
    named: set[str] = set()
    found = phrases(does, you, at)
    strong = any(pr <= 4 for pr, _, _ in found)
    for pr, ph, pts in found:
        if strong and pr > 4:
            continue   # "presses against" says little next to a cut or an atari
        if pts and set(pts) <= named:
            continue
        if pr == 1 and "in atari" in ph and any("in a ladder" in p and set(q) == set(pts)
                                               for _, p, q in phrases(does, you, at)):
            continue
        got.append((pr, ph, pts))
        named |= set(pts)
        if len(got) == n:
            break
    if not got:
        return "", []
    text = got[0][1]
    for _, ph, _ in got[1:]:
        text += (". It also " if "in atari" in got[0][1] else " and ") + ph
    return text, [v for _, _, pts in got for v in pts]


def _telling(does: list[str], you: str, at: str) -> bool:
    """Whether a move does something a story could turn on: a capture, atari, ladder, cut, connection or shape."""
    return any(pr <= 4 for pr, _, _ in phrases(does, you, at))


def _where(v: str, size: int) -> str:
    w = describe(v, size)
    return ("on " if w.endswith("side") else "in ") + w


def _far(a: str, b: str) -> bool:
    if not (COORD.fullmatch(a or "") and COORD.fullmatch(b or "")):
        return False
    return max(abs(_xy(a)[0] - _xy(b)[0]), abs(_xy(a)[1] - _xy(b)[1])) >= FAR


def catalogue(fact: dict[str, Any]) -> list[dict[str, Any]]:
    """Every fact sentence the note may use, numbered from 1, in story order."""
    you, size = fact["you"], fact["size"]
    opp = "W" if you == "B" else "B"
    played, best = fact["your_move"], fact["best_move"]
    kind = fact.get("moment_type") or ""
    out: list[dict[str, Any]] = []

    def add(text: str, marks=(), best_n: int = 0, punish_n: int = 0, groups=(), shade=False, must=False):
        out.append({"id": len(out) + 1, "text": text, "marks": list(marks), "best": best_n, "punish": punish_n,
                    "groups": list(groups), "shade": shade, "must": must})

    # what came before
    last = fact.get("their_last_move") or {}
    s = fact.get("sente") or {}
    if last.get("was_a_big_mistake"):
        tail = ", but it didn't need an answer." if kind == "answered" else ", and this was the moment to punish it."
        add(f"{_colour(opp)}'s last move at {last['move']} was a mistake{tail}", [last["move"]], must=True)
    elif kind in ("answered", "ignored") and s.get("their_last_move"):
        add(f"{_colour(opp)} had just played {s['their_last_move']}.", [s["their_last_move"]])
    wg = fact.get("weak_group") or {}
    stones = wg.get("stones") or []
    if stones:
        g = stones[0]
        cuts = wg.get("cutting_points") or []
        if kind == "missed_attack":
            add(f"{_colour(opp)}'s group at {g} was weak.", groups=[g], shade=True)
        elif kind == "overcautious":
            add(f"Your group at {g} was already safe.", groups=[g], shade=True)
        else:
            add(f"Your group at {g}, shaded on the second board, was weak.", groups=[g], shade=True)
            if cuts:
                add(f"It had an open cutting point at {cuts[0]}.", [cuts[0]], groups=[g])
            if wg.get("how_often_it_dies_at_your_level"):
                add(f"After your move, a group like this {wg['how_often_it_dies_at_your_level']} in games at your "
                    "level.", groups=[g])
    if kind == "answered":
        add(f"{_colour(opp)}'s move didn't threaten anything big, so it could wait.")
        if str(s.get("part_of_a_run", "")).startswith("yes"):
            add("You had answered like this for several moves in a row, while the same bigger move waited.")
    elif kind == "ignored" and s.get("their_follow_up_if_left"):
        f_up = s["their_follow_up_if_left"]
        add(f"{_colour(opp)}'s move threatened a follow-up at {f_up}, bigger than any move elsewhere.", [f_up])
    elif kind == "gote":
        add(f"Your move didn't need an answer, so {_colour(opp)} got to play first somewhere else.")

    # the move played
    ph, pts = _does(fact.get("your_move_purposes") or [], you, played)
    add(f"You played {played}" + (f", which {ph}." if ph else f" {_where(played, size)}."), pts)

    # the better move and how it goes on
    bl = fact.get("best_line") or []
    bp = {p["n"]: p for p in fact.get("best_line_purposes") or []}
    ph, pts = _does((bp.get(1) or {}).get("does", []), you, best)
    if kind == "gote":
        add(f"The better move is 1 at {best} {_where(best, size)}: {_colour(opp)} has to answer it"
            + (f", because it {ph}." if ph else "."), pts, best_n=1)
    elif ph:
        add(f"The better move is 1 at {best} {_where(best, size)}: it {ph}.", pts, best_n=1)
    else:
        add(f"The better move is 1 at {best} {_where(best, size)}, the bigger move here.", best_n=1)
    for k in range(1, min(len(bl), LINE_MOVES)):
        m = bl[k]
        does = (bp.get(k + 1) or {}).get("does", [])
        if k >= 2 and not _telling(does, you, m["move"]):
            continue   # later moves only when they do something the story could need
        ph, pts = _does(does, you, m["move"], n=1)
        if ph:
            add(f"{_colour(m['color'])}'s {k + 1} at {m['move']} {ph}.", pts, best_n=k + 1)
        elif _far(m["move"], bl[k - 1]["move"]):
            add(f"{_colour(m['color'])} then turns to {k + 1} at {m['move']} {_where(m['move'], size)}.",
                best_n=k + 1)
        else:
            add(f"{_colour(m['color'])} answers with {k + 1} at {m['move']}.", best_n=k + 1)

    # what the move played allows
    pl = fact.get("punish_line") or []
    pp = {p["n"]: p for p in fact.get("punish_line_purposes") or []}
    for k in range(min(len(pl), LINE_MOVES)):
        m = pl[k]
        does = (pp.get(k + 1) or {}).get("does", [])
        if k >= 2 and not _telling(does, you, m["move"]):
            continue
        ph, pts = _does(does, you, m["move"], n=2 if k == 0 else 1)
        who = _colour(m["color"])
        if k == 0:
            add(f"After {played}, {who} plays 1 at {m['move']} (second board)" + (f", which {ph}." if ph else "."),
                pts, punish_n=1)
        else:
            add(f"Then {who} plays {k + 1} at {m['move']} (second board)" + (f", which {ph}." if ph else "."),
                pts, punish_n=k + 1)

    # what changes
    for g in (fact.get("groups_that_swung_after_your_move") or [])[:2]:
        s0 = _nearest([v for v in g["stones"] if v != played] or g["stones"], played)
        whose = "your" if g["color"] == you else f"{_colour(g['color'])}'s"
        if g["owner_before"] > 0.3 and g["owner_after"] < -0.3:
            add(f"After {played}, {whose} stones at {s0} are in danger.", groups=[s0])
        elif g["owner_before"] < -0.3 and g["owner_after"] > 0.3:
            add(f"After {played}, {whose} stones at {s0} are safe again.", groups=[s0])
    flips = fact.get("territory_map_flips") or {}
    if not stones and kind not in ("answered", "ignored", "gote") and len(flips.get("became_theirs") or []) >= 3:
        add(f"After {played}, the shaded points on the second board go to {_colour(opp)}.", shade=True)
    loss = fact.get("confirmed_loss_200_visits") or fact.get("point_loss") or 0
    if kind not in ("overcautious", "answered") and loss >= 8:
        add("This was a big mistake.")
    hp = (fact.get("human_at_your_level") or {}).get("best_move")
    if hp is not None and hp < 0.05:
        add("The better move is not an easy one to see.")
    return out


def facts_text(cat: list[dict[str, Any]]) -> str:
    return "\n".join(f"[{f['id']}] {f['text']}" + (" (must use)" if f["must"] else "") for f in cat)


LOWER_START = re.compile(r"^(The|You|Your|It|Then|After|This|A)\b")
JOINERS = ("and", "but", "so", "because", "while", "which", "then", "since")
MAX_FACTS = 6
# what a move does on the board: only a fact may say it, so a sentence of the model's own that says it is left out
MOVE_CLAIM = re.compile(r"\b(?:atari|captur\w*|cut(?:s|ting)?|connect\w*|join\w*|link\w*|ladders?|empty triangle|"
                        r"tiger's mouth|ponnuki|shaded)\b", re.I)
SENTENCE = re.compile(r"[^.!?]+[.!?]*")


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z']+", text.lower()))


def _echo(sentence: str, facts: list[str]) -> bool:
    """A sentence of the model's own that mostly repeats a fact's words ("This was a big mistake.")."""
    w = _words(sentence)
    return len(w) >= 3 and any(len(w & _words(f)) >= 0.75 * len(w) for f in facts)


def _tokens(plan: str) -> list[tuple[str, Any]]:
    """The plan as ("facts", [ids]) and ("text", words) pieces, in order."""
    out: list[tuple[str, Any]] = []
    at = 0
    for m in MARKER.finditer(plan):
        if plan[at:m.start()].strip():
            out.append(("text", plan[at:m.start()]))
        out.append(("facts", [int(n) for n in re.findall(r"\d+", m[1])]))
        at = m.end()
    if plan[at:].strip():
        out.append(("text", plan[at:]))
    return out


def _in_story_order(pieces: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
    """The facts in the order they are numbered (what came before, the move played, the better line, what the move
    allowed, what changes), each with the words of its own that follow it, so the two boards' moves never get mixed
    up. Words before the first fact stay first."""
    head: list[tuple[str, Any]] = []
    chunks: list[list[tuple[str, Any]]] = []
    for kind, v in pieces:
        if kind == "facts":
            chunks.append([(kind, v)])
        elif chunks:
            chunks[-1].append((kind, v))
        else:
            head.append((kind, v))
    chunks.sort(key=lambda c: min(c[0][1]))
    return head + [p for c in chunks for p in c]


def assemble(plan: str, lesson: str, cat: list[dict[str, Any]], fact: dict[str, Any]
             ) -> tuple[dict[str, Any] | None, list[str]]:
    """The note a plan stands for: each [n] replaced by fact n's sentence, the boards set from the facts used.
    Returns (note, []) or (None, errors in words the writer can act on).

    The model's own words never carry a fact: a sentence of its own that only retypes points of the facts it used
    (an echo of a fact) is dropped, and words that run on from a fact ("[6] cuts and protects") are dropped up to the
    end of that sentence, so the code's wording is the only one that reaches the reader."""
    by_id = {f["id"]: f for f in cat}
    errs: list[str] = []
    tokens = _tokens(plan)
    used = [n for kind, v in tokens if kind == "facts" for n in v]
    unknown = sorted({n for n in used if n not in by_id})
    if unknown:
        errs.append(f"there is no fact {', '.join(map(str, unknown))}: the facts are numbered 1 to {len(cat)}")
    twice = sorted({n for n in used if used.count(n) > 1})
    if twice:
        errs.append(f"fact {', '.join(map(str, twice))} is used more than once: use each fact once")
    better = next((f["id"] for f in cat if f["best"] == 1 and f["text"].startswith("The better move")), None)
    if better and better not in used:
        errs.append(f"say what the better move is: use fact [{better}]")
    must = [f["id"] for f in cat if f["must"] and f["id"] not in used]
    if len(set(used)) + len(must) > MAX_FACTS:
        keep = ", ".join(f"[{n}]" for n in [better] if n)
        errs.append(f"you used {len(set(used))} facts: use at most {MAX_FACTS - len(must)}. Keep {keep} and the few "
                    "others the story needs most, and leave the rest out")
    if errs:
        return None, errs

    fact_points = {v for n in used for v in COORD.findall(by_id[n]["text"])}
    pieces: list[tuple[str, Any]] = [("facts", must)] if must else []
    stray: set[str] = set()
    dropped: list[str] = []
    for i, (kind, v) in enumerate(tokens):
        if kind == "facts":
            pieces.append((kind, v))
            continue
        text = v
        if i > 0 and tokens[i - 1][0] == "facts":
            first = re.match(r"\s*([A-Za-z']+)", text)
            if first and first[1][0].islower() and first[1] not in JOINERS:
                run_on = SENTENCE.match(text)
                dropped.append(run_on[0].strip())
                text = text[run_on.end():]   # runs on from the fact
        kept = []
        for sent in SENTENCE.findall(text):
            pts = set(COORD.findall(sent))
            if pts and pts <= fact_points or _echo(sent, [by_id[n]["text"] for n in set(used) | set(must)]):
                dropped.append(sent.strip())
                continue   # retypes the facts it sits next to: the facts already say it
            if not pts and MOVE_CLAIM.search(sent):
                dropped.append(sent.strip())
                continue   # says what a move does in its own words
            stray |= pts - fact_points
            kept.append(sent)
        if "".join(kept).strip():
            pieces.append(("text", "".join(kept)))
    if stray:
        errs.append("your own words name points (" + ", ".join(sorted(stray)) + ") that no fact you used names: only "
                    "the facts name points, so write just the fact's number, like [3]")
    own = " ".join(v for kind, v in pieces if kind == "text")
    digits = re.findall(r"\d+", COORD.sub(" ", own))
    if digits:
        errs.append("your own words have numbers (" + ", ".join(digits) + "): write just the fact's number in square "
                    "brackets, and no other numbers")
    if errs:
        return None, errs

    pieces = _in_story_order(pieces)
    out = ""
    for i, (kind, v) in enumerate(pieces):
        if kind == "text":
            out += " " + v.strip()
            continue
        texts = [by_id[n]["text"] for n in v]
        before = out.rstrip()
        if before and not before.endswith((".", "!", "?", ":")):
            # "Instead, [2]" or "and [2]" carries on the sentence; "the bigger move was on the left [3]" cites the
            # fact at the end of a sentence of its own, so that sentence ends there and the fact starts the next
            if before.endswith(",") or before.split()[-1].lower() in JOINERS:
                texts[0] = LOWER_START.sub(lambda w: w[0].lower(), texts[0])
            else:
                out = before + "."
        nxt = pieces[i + 1][1].lstrip() if i + 1 < len(pieces) and pieces[i + 1][0] == "text" else ""
        if nxt and (nxt[0] in ",;" or nxt.split(" ", 1)[0] in JOINERS):
            texts[-1] = texts[-1].rstrip(".")
        out += " " + " ".join(texts)
    text = re.sub(r"\s+([.,;:!?])", r"\1", out)
    text = re.sub(r"([.!?])\s*\.", r"\1", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    chosen = [by_id[n] for n in set(used) | set(must)]
    note = {
        "lesson": lesson.strip(),
        "text": text,
        "best_len": max([f["best"] for f in chosen] + [1]),
        "punish_len": max([f["punish"] for f in chosen] + [0]),
        "extra_marks": sorted({v for f in chosen for v in f["marks"]} - {fact["your_move"], fact["best_move"]}),
        "shade": any(f["shade"] for f in chosen),
        "group_stones": sorted({v for f in chosen for v in f["groups"]}),
        "plan": plan.strip(),
        "dropped": dropped,
    }
    return note, []
