"""Estimate a player's strength from their moves when the SGF has no rank.

KataGo's human-style model predicts the move a player of a given rank would choose. For each rank profile we take
the mean log-probability the model gives to the moves this player actually played; the profile that explains the
moves best is the estimate, and every profile close to it forms the range. One game is a small sample, so the
answer is a range, and the model only tells levels apart from 20k up: weaker play shows as "20k or weaker".
"""

from __future__ import annotations

import math
from typing import Any

from .analyze import KATAGO_RULES, policy_index

# Weakest first. The human model covers rank_20k .. rank_9d; steps of 3 keep the query count small.
PROFILES = ["20k", "17k", "14k", "11k", "8k", "5k", "2k", "2d", "5d"]
# Profiles whose mean log-probability is within this many nats of the best one are kept in the range.
TOLERANCE = 0.03
MIN_MOVES = 15
SYMMETRIES = 8
FLOOR = 1e-6


def profile_name(rank: str) -> str:
    return f"rank_{rank}"


def fit(scores: dict[str, float]) -> dict[str, Any] | None:
    """Turn {rank: mean log-probability} into an estimate: best rank, range (weakest, strongest) and a label."""
    ranked = [r for r in PROFILES if r in scores]
    if not ranked:
        return None
    best = max(ranked, key=lambda r: scores[r])
    i = ranked.index(best)
    lo = hi = i
    while lo > 0 and scores[ranked[lo - 1]] >= scores[best] - TOLERANCE:
        lo -= 1
    while hi < len(ranked) - 1 and scores[ranked[hi + 1]] >= scores[best] - TOLERANCE:
        hi += 1
    weakest, strongest = ranked[lo], ranked[hi]
    if lo == 0:
        label = "20k or weaker" if hi == 0 else f"{strongest} or weaker"
    elif weakest == strongest:
        label = f"about {best}"
    else:
        label = f"about {weakest} to {strongest}"
    return {"rank": best, "weakest": weakest, "strongest": strongest, "label": label,
            "scores": {r: round(scores[r], 4) for r in ranked}}


def mean_log_prob(policies: list[list[float] | None], moves: list[str], size: int) -> float | None:
    """Mean log-probability of the played moves; passes and missing policies are skipped."""
    total, n = 0.0, 0
    for pol, mv in zip(policies, moves):
        if pol is None or mv == "pass":
            continue
        idx = policy_index(mv, size)
        if idx >= len(pol) or pol[idx] < 0:
            continue
        total += math.log(max(pol[idx], FLOOR))
        n += 1
    return total / n if n else None


def _request(game: dict[str, Any], turns: list[int], profile: str, rules_default: str, qid: str) -> dict[str, Any]:
    rules = (game.get("rules") or "").lower()
    req: dict[str, Any] = {
        "id": qid,
        "initialStones": [[c, v] for c in ("B", "W") for v in game["setup"][c]],
        "moves": [[m["color"], m["gtp"]] for m in game["moves"]],
        "rules": rules if rules in KATAGO_RULES else rules_default,
        "komi": game["komi"],
        "boardXSize": game["board_size"],
        "boardYSize": game["board_size"],
        "analyzeTurns": turns,
        "maxVisits": 1,
        "includePolicy": True,
        # average the network over all 8 board orientations: one orientation picked at random per position made
        # the estimate wobble between runs
        "overrideSettings": {"humanSLProfile": profile_name(profile), "rootNumSymmetriesToSample": SYMMETRIES},
    }
    if game["moves"] and game["setup"]["B"] and not game["setup"]["W"] and game["moves"][0]["color"] == "W":
        req["initialPlayer"] = "W"
    return req


def estimate(engine, game: dict[str, Any], color: str, rules_default: str, human_main: bool = False) -> dict[str, Any] | None:
    """Estimate the strength of the player of `color` ("B" or "W").

    Needs an engine with the human model: either added to a normal engine (moves read from humanPolicy), or, faster,
    loaded as the main model (human_main=True, moves read from policy, one network evaluation per position)."""
    if not (engine.has_human or human_main):
        return None
    turns = [i for i, m in enumerate(game["moves"]) if m["color"] == color]
    if len(turns) < MIN_MOVES:
        return None
    played = [game["moves"][t]["gtp"] for t in turns]
    for p in PROFILES:
        engine.submit(_request(game, turns, p, rules_default, f"{game['game_id']}-strength-{color}-{p}"))
    scores: dict[str, float] = {}
    for p in PROFILES:
        resps = engine.wait(f"{game['game_id']}-strength-{color}-{p}", len(turns))
        s = mean_log_prob([r.get("policy" if human_main else "humanPolicy") for r in resps], played, game["board_size"])
        if s is not None:
            scores[p] = s
    return fit(scores)
