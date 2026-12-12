"""Why a move lost points, from the board checks (patterns.py), and whether players at your level find the better
move. Used to sort the review's moments (review_parts.py) and by the themes step."""

from __future__ import annotations

from typing import Any

COSTLY = 2.0   # points lost for a move to count as costly
DECIDED = 0.10  # positions where the mover's winrate is <10% or >90% are 'already decided'
OTHER = "other"

# Checked in this order; a move goes under the first reason it matches, so every point lost is counted once.

REASONS: list[tuple[str, str, set[str]]] = [
    ("group", "Left your own group weak",
     {"own_group_unsettled", "weakened_own_group", "atari_ignored", "self_atari"}),
    ("cut", "Missed a cut or connection", {"best:cut", "best:connection", "best:saves_atari"}),
    ("capture", "Missed a capture or atari", {"best:capture", "best:atari_given", "best:double_atari", "best:ladder"}),
    ("small", "Played small while a bigger area was open", {"smaller_area"}),
]

# Whether players at your level find the better move (derive's rank_relative): sort order and the tag shown.
REACH = {"missed_findable": (0, "within reach"), "missed": (1, "in between"), "rank_typical_error": (1, "in between"),
         "beyond_rank": (2, "hard to see at your level")}


def reach_of(row: dict[str, Any]) -> tuple[int, str]:
    """(order, tag) for a move: within reach first, hard to see last; (1, "") when it wasn't judged."""
    return REACH.get(row.get("rank_relative") or "", (1, ""))


def reason_of(signals: list[str], best_signals: list[str]) -> str:
    s = set(signals) | set(best_signals)
    for key, _, tags in REASONS:
        if s & tags:
            return key
    return OTHER
