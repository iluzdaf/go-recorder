"""Why a move lost points (used by the game page and the themes step). Each costly move is looked at twice, and each look adds up to 100%:
what you missed (what the better move would have done) and how your move fell short (what was wrong with the move
you played). Each move also keeps one main reason, used to group 'Your biggest mistakes'."""

from __future__ import annotations

import html
from typing import Any

COSTLY = 2.0   # points lost for a move to count as costly
DECIDED = 0.10  # positions where the mover's winrate is <10% or >90% are 'already decided'

# Checked in this order; a move goes under the first reason it matches, so every point lost is counted once.
REASONS: list[tuple[str, str, set[str]]] = [
    ("group", "Left your own group weak",
     {"own_group_unsettled", "weakened_own_group", "atari_ignored", "self_atari"}),
    ("cut", "Missed a cut or connection", {"best:cut", "best:connection", "best:saves_atari"}),
    ("capture", "Missed a capture or atari", {"best:capture", "best:atari_given", "best:double_atari", "best:ladder"}),
    ("small", "Played small while a bigger area was open", {"smaller_area"}),
]
# Within a reason, what exactly the board check saw: the first tag that fits, in this order.
SUBS: dict[str, list[tuple[str, str]]] = {
    "group": [("atari_ignored", "left stones in atari"), ("self_atari", "put your own stones in atari"),
              ("weakened_own_group", "your move made your group weaker"),
              ("own_group_unsettled", "left a nearby group unsettled")],
    "cut": [("best:saves_atari", "didn't save stones in atari"), ("best:cut", "missed a cut"),
            ("best:connection", "missed a connection")],
    "capture": [("best:capture", "missed a capture"), ("best:double_atari", "missed a double atari"),
                ("best:ladder", "missed a ladder"), ("best:atari_given", "missed an atari")],
    "small": [("smaller_area", "seen by the board check")],
}
LIKELY_SUB = "likely, judged from the position"


def sub_of(reason: str, signals: list[str], best_signals: list[str]) -> str:
    s = set(signals) | set(best_signals)
    return next((label for tag, label in SUBS.get(reason, []) if tag in s), "")


OTHER = ("other", "Unclear")
# What the writer may judge a move no check fits to be, from the move's checked facts (themes.py). Such a move is
# counted under that reason as "likely"; the rest are Unclear. THEME_REASON maps each theme to a reason key.
PICKED = {"shape": "Slow or awkward shape", "endgame": "Took a smaller endgame move", "reading": "Lost a local fight"}
THEME_REASON = {"groups": "group", "cutting": "cut", "captures": "capture", "direction": "small", "shape": "shape",
                "endgame": "endgame", "fights": "reading"}
REASON_LABEL = {k: label for k, label, _ in REASONS} | PICKED | {OTHER[0]: OTHER[1]}
REASON_COLOR = {"group": "#d62728", "cut": "#257de0", "capture": "#9467bd", "small": "#e6a020", "shape": "#2ca02c",
                "endgame": "#17becf", "reading": "#8c564b", "other": "#9c9c9c"}
REASON_HINT = {
    "group": "Before you play elsewhere, check that the group next to the action can live and isn't left with a cut.",
    "cut": "Look for the cutting points between your stones and the opponent's: cut theirs, connect yours.",
    "capture": "Check every group short of liberties, yours and theirs, before you play elsewhere.",
    "small": "Before a local move, look for the biggest open area on the board.",
    "shape": "Before a solid move, ask whether a lighter, more active move does the same job.",
    "endgame": "In the endgame, compare the sizes of the moves left, and play the ones that must be answered first.",
    "reading": "In a fight, read the next two or three moves before you play.",
    "other": "",
}


# Whether players at your level find the better move (derive's rank_relative): sort order and the tag shown.
REACH = {"missed_findable": (0, "within reach"), "missed": (1, "in between"), "rank_typical_error": (1, "in between"),
         "beyond_rank": (2, "hard to see at your level")}


def reach_of(row: dict[str, Any]) -> tuple[int, str]:
    """(order, tag) for a move: within reach first, hard to see last; (1, "") when it wasn't judged."""
    return REACH.get(row.get("rank_relative") or "", (1, ""))


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))


def reason_of(signals: list[str], best_signals: list[str]) -> str:
    s = set(signals) | set(best_signals)
    for key, _, tags in REASONS:
        if s & tags:
            return key
    return OTHER[0]


def costly_moves(rows: list[dict[str, Any]], pats: list[dict[str, Any]], contested,
                 picks: dict[tuple[str, int], str] | None = None,
                 waits: set[tuple[str, int]] | None = None,
                 corners: set[tuple[str, int]] | None = None) -> list[dict[str, Any]]:
    """Your moves that lost COSTLY+ points while the game was undecided, each with its main reason.

    picks: themes the writer chose for moves no board check could place (themes.load_picks). Such a move gets the
    picked reason and `likely` True; a move a check places, or one without a pick, keeps its reason, `likely` False.
    waits: (game, move) of your moves that answered a move that could wait (sente.py). Each move also gets `miss`,
    `miss_sub` and `how` for the two tables (missed_and_how).
    corners: (game, move) of your opening moves that skipped an open corner or side the better move took (corner,
    side, center); such a move counts as too small, with `how_sub` CORNER_SUB.
    """
    by_key = {(p["game_id"], p["move_number"]): p for p in pats}
    out = []
    for r in contested([r for r in rows if r["is_me"] and r["point_loss"] >= COSTLY]):
        key = (r["game_id"], r["move_number"])
        p = by_key.get(key)
        if p:
            reason = reason_of(p["signals"], p["best_signals"])
            likely = reason == OTHER[0] and (picks or {}).get(key) in THEME_REASON
            m = {**r, "reason": THEME_REASON[picks[key]] if likely else reason, "likely": likely,
                 "sub": LIKELY_SUB if likely else sub_of(reason, p["signals"], p["best_signals"])}
            m["miss"], m["miss_sub"], m["how"] = missed_and_how(m, p["signals"], p["best_signals"], key in (waits or ()),
                                                                 key in (corners or ()))
            m["how_sub"] = CORNER_SUB if m["how"] == "small" and key in (corners or ()) else ""
            out.append(m)
    return out


MISSES = ("group", "cut", "capture")   # what the better move would have done; "small" is about the move you played
MISS_LABEL = {"group": "Your own group needed help", "cut": "A cut or connection", "capture": "A capture or atari",
              "bigger": "Nothing urgent, just a bigger point", "unclear": "Unclear"}
MISS_SUB = {"left stones in atari": "stones were in atari", "put your own stones in atari": "you put your own stones in atari",
            "your move made your group weaker": "your move made the group weaker",
            "left a nearby group unsettled": "a nearby group was unsettled", "didn't save stones in atari": "stones to save from atari",
            "missed a cut": "a cut", "missed a connection": "a connection", "missed a capture": "a capture",
            "missed a double atari": "a double atari", "missed a ladder": "a ladder", "missed an atari": "an atari"}
HOW_LABEL = {"wait": "Answered a move that could wait", "small": "Too small while a bigger area was open",
             "spot": "Right area, wrong move", "unclear": "Unclear"}
HOW_HINT = {"wait": "Before you answer, ask: does their move threaten something bigger than the best move elsewhere? "
                    "If not, play the big point.",
            "small": REASON_HINT["small"], "spot": "", "unclear": ""}


CORNER_SUB = "skipped an open corner or side in the opening"
CORNER_MIN = 0.02   # the corner, side, center sub-row is shown from this share of all costly points


def missed_and_how(m: dict[str, Any], signals: list[str], best_signals: list[str], waited: bool,
                   corner: bool = False) -> tuple[str, str, str]:
    """(miss, miss_sub, how) for one costly move.

    miss: the first of group, cut, capture a board check saw (or the writer judged likely), else "bigger".
    how: "wait" when the move answered one that could wait (also when it was small as well), else "small" when a
    bigger area was open, else "spot": you played where it mattered but picked the wrong point.
    A move that neither look says anything about is "unclear" in both.
    """
    s = set(signals) | set(best_signals)
    miss = next((k for k, _, tags in REASONS if k in MISSES and s & tags), None)
    sub = MISS_SUB.get(sub_of(miss, signals, best_signals), "") if miss else ""
    if not miss and m["likely"] and m["reason"] in MISSES:
        miss, sub = m["reason"], LIKELY_SUB
    how = ("wait" if waited else
           "small" if corner or "smaller_area" in s or (m["likely"] and m["reason"] == "small") else "spot")
    if not miss:
        miss, how = ("unclear", "unclear") if how == "spot" else ("bigger", how)
    return miss, sub, how


def _shares(costly: list[dict[str, Any]], field: str, last: tuple[str, ...]) -> list[tuple[str, float]]:
    acc: dict[str, float] = {}
    for m in costly:
        acc[m[field]] = acc.get(m[field], 0.0) + m["point_loss"]
    out = sorted(((k, v) for k, v in acc.items() if k not in last), key=lambda t: t[1], reverse=True)
    return out + [(k, acc[k]) for k in last if k in acc]


def reason_totals(costly: list[dict[str, Any]]) -> list[tuple[str, int, float]]:
    """(reason, moves, points lost), biggest first, with Other always last."""
    acc: dict[str, list[float]] = {}
    for m in costly:
        acc.setdefault(m["reason"], []).append(m["point_loss"])
    out = sorted(((k, len(v), sum(v)) for k, v in acc.items() if k != "other"), key=lambda t: t[2], reverse=True)
    if "other" in acc:
        out.append(("other", len(acc["other"]), sum(acc["other"])))
    return out


def _pct(pts: float, tot: float) -> str:
    v = 100 * pts / tot
    return "under 1%" if 0 < v < 0.5 else f"{v:.0f}%"


def miss_subs(costly: list[dict[str, Any]], key: str) -> list[tuple[str, float]]:
    """One missed thing's points by what exactly it was, biggest first, the likely part last. Empty when only one."""
    acc: dict[str, float] = {}
    for m in costly:
        if m["miss"] == key and m["miss_sub"]:
            acc[m["miss_sub"]] = acc.get(m["miss_sub"], 0.0) + m["point_loss"]
    out = sorted(((k, v) for k, v in acc.items() if k != LIKELY_SUB), key=lambda t: t[1], reverse=True)
    if LIKELY_SUB in acc:
        out.append((LIKELY_SUB, acc[LIKELY_SUB]))
    return out if len(out) > 1 else []


def _bar(pts: float, tot: float, color: str) -> str:
    return (f"<td style='width:40%'><div style='background:{color};height:10px;border-radius:3px;"
            f"width:{max(1.0, 100 * pts / tot):.0f}%'></div></td>")


def build_why_section(costly: list[dict[str, Any]]) -> str:
    """Two tables over the same costly points, each adding up to 100%: what you missed, and how your move fell short."""
    if not costly:
        return ""
    tot = sum(m["point_loss"] for m in costly)
    miss = _shares(costly, "miss", ("bigger", "unclear"))
    how = _shares(costly, "how", ("spot", "unclear"))
    H = ["<h2>Why you lost points</h2><div class='card'>"]
    H.append("<p>Every costly move is looked at twice. Both tables cover the same points, and each adds up to 100%.</p>")
    H.append("<h3>What you missed</h3><p class='note'>What the better move would have done.</p>")
    top = next((t for t in miss if t[0] in MISSES), None)
    if top:
        H.append(f"<p class='lead'>Most often: <b>{_e(MISS_LABEL[top[0]].lower())}</b>, {_pct(top[1], tot)} of the points "
                 f"you lost on costly moves.</p><p>{_e(REASON_HINT[top[0]])}</p>")
    H.append("<table><tr><th></th><th class='n'>Share</th><th></th></tr>")
    for key, pts in miss:
        color = REASON_COLOR.get(key, REASON_COLOR["small"] if key == "bigger" else REASON_COLOR["other"])
        name = f"<a href='#why-{key}'><b>{_e(MISS_LABEL[key])}</b></a>" if key in MISSES else f"<b>{_e(MISS_LABEL[key])}</b>"
        H.append(f"<tr><td>{name}</td><td class='n'><b>{_pct(pts, tot)}</b></td>{_bar(pts, tot, color)}</tr>")
        for label, sp in miss_subs(costly, key):
            H.append(f"<tr class='note'><td style='padding-left:28px'>{_e(label)}</td><td class='n'>{_pct(sp, tot)}</td><td></td></tr>")
    H.append("</table>")
    H.append("<h3>How your move fell short</h3><p class='note'>What was wrong with the move you played.</p>")
    top = next((t for t in how if t[0] in ("wait", "small")), None)
    if top:
        H.append(f"<p class='lead'>Most often: <b>{_e(HOW_LABEL[top[0]].lower())}</b>, {_pct(top[1], tot)} of the points "
                 f"you lost on costly moves.</p><p>{_e(HOW_HINT[top[0]])}</p>")
    H.append("<table><tr><th></th><th class='n'>Share</th><th></th></tr>")
    for key, pts in how:
        color = {"wait": "#257de0", "small": REASON_COLOR["small"], "spot": "#2ca02c"}.get(key, REASON_COLOR["other"])
        H.append(f"<tr><td><b>{_e(HOW_LABEL[key])}</b></td><td class='n'><b>{_pct(pts, tot)}</b></td>{_bar(pts, tot, color)}</tr>")
        corner = sum(m["point_loss"] for m in costly if m["how"] == key and m.get("how_sub") == CORNER_SUB)
        if key == "small" and corner / tot >= CORNER_MIN:
            for label, sp in ((CORNER_SUB, corner), ("other small moves", pts - corner)):
                H.append(f"<tr class='note'><td style='padding-left:28px'>{_e(label)}</td><td class='n'>{_pct(sp, tot)}</td><td></td></tr>")
    H.append("</table>")
    H.append("<p class='note'>A small reply to a move that could wait counts as answering a move that could wait. "
             "\"Right area, wrong move\" means you played where it mattered but picked the wrong point.</p></div>")
    return "".join(H)
