"""The fixed list of mistake themes, so mistakes can be counted by theme across games.

Code first: a theme is set by code wherever a check backs it, in this order:
  1. the group-safety and sente detectors (playouts and threat tests),
  2. the corner-side-center check,
  3. the report card's reasons (report_why.py: board checks on the move played and on the better move), so a
     game report and the report card always agree.
Only when none of those fires is the moment left in "fights" with source "none". For those, the writer (an LLM)
may pick a theme from LLM_CHOICES, given the explanation already written for the move or its checked facts
(pick_themes). It answers "unclear" unless the entry names the cause; an unclear move keeps its place.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

from .report_why import reason_of

# key -> title shown in reports, in the order sections appear.
THEMES = {
    "captures": "Atari and captures",
    "cutting": "Cutting and connecting",
    "fights": "Fights and reading",
    "direction": "Where to play",
    "shape": "Shape",
    "endgame": "Endgame",
    "groups": "Keeping groups safe",
    "sente": "Sente and gote",
}
REASON_THEME = {"group": "groups", "cut": "cutting", "capture": "captures", "small": "direction"}

# What the LLM may answer for a move no check could place. Sente is left to its detector.
LLM_CHOICES = {
    "captures": "a missed atari or capture, or stones left to be captured",
    "cutting": "a cut that was missed or allowed, or a connection that was missed",
    "groups": "a group of the player's left weak, or a weak enemy group not attacked",
    "direction": "playing in a small area while a bigger one was open; the wrong side or direction",
    "shape": "bad shape or a slow, heavy or overconcentrated move",
    "endgame": "an endgame move that was smaller than another, or in the wrong order",
    "fights": "a local fight lost by reading: the entry shows stones or a group lost in the exchange",
    "unclear": "the entry does not show the cause",
}
UNCLEAR = "unclear"   # an answer, not a theme: the move stays where code left it


def theme_for(row: dict[str, Any], pattern: dict[str, Any] | None = None, detector: str | None = None,
              csc_flagged: bool = False) -> tuple[str, str]:
    """(theme, source) for one mistake. source: 'detector', 'proverb', 'signals' or 'none'."""
    if detector in ("groups", "sente"):
        return detector, "detector"
    if csc_flagged:
        return "direction", "proverb"
    if pattern:
        reason = reason_of(pattern.get("signals", []), pattern.get("best_signals", []))
        if reason in REASON_THEME:
            return REASON_THEME[reason], "signals"
    return "fights", "none"


SCHEMA = {
    "type": "object",
    "properties": {"themes": {"type": "array", "items": {
        "type": "object",
        "properties": {"move_number": {"type": "integer"}, "theme": {"type": "string", "enum": list(LLM_CHOICES)},
                       "evidence": {"type": "string", "description": "the phrase copied word for word from the entry "
                                    "that names the cause; empty when the theme is unclear"}},
        "required": ["move_number", "theme", "evidence"]}}},
    "required": ["themes"],
}


FACT_KEYS = ("your_move", "best_move", "best_line_purposes", "punish_line_purposes", "findings_your_move",
             "findings_best_move", "groups_that_swung_after_your_move", "territory_map_flips",
             "short_of_liberties_before", "board")


def note_item(row: dict[str, Any], note: dict[str, Any]) -> dict[str, Any]:
    """A mistake described by the explanation already written for it."""
    return {"move_number": row["move_number"], "phase": row["phase"], "lesson": note["lesson"], "text": note["text"]}


def fact_item(row: dict[str, Any], fact: dict[str, Any]) -> dict[str, Any]:
    """A mistake with no written explanation, described by its checked facts (coach.coach_facts)."""
    view = {k: fact[k] for k in FACT_KEYS if fact.get(k)}
    return {"move_number": row["move_number"], "phase": row["phase"], "lesson": "",
            "text": "Checked facts (no note written): " + json.dumps(view, ensure_ascii=False)}


def prompt_for(items: list[dict[str, Any]]) -> str:
    choices = "\n".join(f"- {k}: {v}" for k, v in LLM_CHOICES.items())
    moves = "\n\n".join(f"Move {i['move_number']} ({i['phase']})." + (f" Lesson: {i['lesson']}" if i["lesson"] else "")
                        + f"\n{i['text']}" for i in items)
    return ("Each entry below is one mistake from a game of Go: either a teacher's note, or checked facts about the "
            "position (the better line and what each move does, the opponent's reply, groups and territory that "
            "changed owner, board checks; X = Black, O = White). For each, pick the ONE theme that says what went "
            "wrong, but only when the entry itself names the cause: a note that says it, or a fact that shows it (a "
            "line move's stated purpose, a group or area that changed owner, a board check). Don't infer a cause from "
            "the phase, the coordinates or the board picture alone. When the entry doesn't name the cause, answer "
            "unclear; that is the right answer for many entries. Don't answer endgame only because the move was "
            "played in the endgame. For every theme other than unclear, the answer must include `evidence`: a phrase "
            "of at least three words copied word for word from that entry that names the cause. The phase line "
            "(\"Move N (endgame).\") doesn't count. If no such phrase exists, answer unclear.\n\n"
            f"Themes:\n{choices}\n\nMistakes:\n\n{moves}\n\nReturn the JSON object only.")


def _hash(item: dict[str, Any]) -> str:
    return hashlib.sha1(json.dumps([item["lesson"], item["text"], sorted(LLM_CHOICES.items()), "evidence-v1"])
                        .encode()).hexdigest()[:12]


def _norm(s: str) -> str:
    return " ".join(s.lower().replace('"', "").replace("\\", "").split())


def _quoted(evidence: str, item: dict[str, Any]) -> bool:
    """True when the evidence has at least three words and appears word for word in the entry."""
    e = _norm(evidence or "")
    return len(e.split()) >= 3 and e in _norm(item["lesson"] + " " + item["text"])


def pick_themes(items: list[dict[str, Any]], path: Path, runner: Callable[[str], dict[str, Any]] | None,
                log=print) -> dict[int, str]:
    """Themes for moves no check could place: {move_number: theme}. items: [{move_number, phase, lesson, text}].

    Cached in `path` by a hash of the note, so a theme is only asked for again when its note changes. With no
    runner (or when the call fails) only cached answers are returned; the rest stay in "fights".
    """
    old = json.loads(path.read_text()) if path.exists() else {}
    out, ask = {}, []
    for i in items:
        c = old.get(str(i["move_number"]))
        if c and c.get("hash") == _hash(i) and c.get("theme") in LLM_CHOICES:
            out[i["move_number"]] = c["theme"]
        else:
            ask.append(i)
    if ask and runner:
        try:
            answer = runner(prompt_for(ask)).get("themes", [])
            got = {t["move_number"]: (t["theme"], t.get("evidence", "")) for t in answer}
        except Exception as e:  # noqa: BLE001
            log(f"  themes: couldn't ask ({e}); those moves stay under {THEMES['fights']}")
            got = {}
        rejected = 0
        for i in ask:
            th, ev = got.get(i["move_number"], (None, ""))
            if th not in LLM_CHOICES:
                continue
            entry = {"theme": th, "hash": _hash(i), "source": "llm"}
            if th != UNCLEAR:
                if _quoted(ev, i):
                    entry["evidence"] = ev
                else:   # the quote isn't in the entry: the cause isn't named there
                    entry = {"theme": UNCLEAR, "hash": entry["hash"], "source": "llm", "rejected": th}
                    rejected += 1
            out[i["move_number"]] = entry["theme"]
            old[str(i["move_number"])] = entry
        if got:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(old, indent=1))
            log(f"  themes: picked for {len([i for i in ask if i['move_number'] in out])} move(s)"
                + (f", {rejected} turned to unclear (quote not in the entry)" if rejected else ""))
    return out


CHUNK = 10   # mistakes per LLM call


def other_costly(rows: list[dict[str, Any]], pats: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    """One game's rows that the report card counts as costly but no board check could place (its "Other")."""
    from .report import DECIDED
    from .report_why import COSTLY
    out = []
    for r in rows:
        p = pats.get(r["move_number"])
        if (r["is_me"] and r["point_loss"] >= COSTLY and DECIDED <= r["winrate_before"] <= 1 - DECIDED and p
                and reason_of(p["signals"], p["best_signals"]) == "other"):
            out.append(r)
    return out


def run_themes_game(data: Path, game: dict[str, Any], rows: list[dict[str, Any]], pats: dict[int, dict[str, Any]],
                    runner: Callable[[str], dict[str, Any]] | None, log=print) -> Path:
    """Pick a theme for each of a game's "Other" costly moves: from its note when one was written, else its facts."""
    from .coach import coach_facts

    gid = game["game_id"]
    path = data / "derived" / "game_themes" / f"{gid}.json"
    np = data / "derived" / "game_notes" / f"{gid}.json"
    notes = {n["move_number"]: n for n in json.loads(np.read_text())} if np.exists() else {}
    pats_by = {(gid, mv): p for mv, p in pats.items()}
    items = []
    for r in other_costly(rows, pats):
        if r["move_number"] in notes:
            items.append(note_item(r, notes[r["move_number"]]))
        else:
            f = coach_facts(rows, pats_by, {gid: game}, [r], data / "deep")
            if f:
                items.append(fact_item(r, f[0]))
    for k in range(0, len(items), CHUNK):
        pick_themes(items[k:k + CHUNK], path, runner, log)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}")
    return path


def load_picks(data: Path) -> dict[tuple[str, int], str]:
    """Every theme the writer picked, by (game_id, move_number)."""
    out = {}
    d = data / "derived" / "game_themes"
    for p in sorted(d.glob("*.json")) if d.exists() else []:
        if "-for-" in p.stem:
            continue
        for mv, v in json.loads(p.read_text()).items():
            if v.get("theme") in LLM_CHOICES and v["theme"] != UNCLEAR:
                out[(p.stem, int(mv))] = v["theme"]
    return out
