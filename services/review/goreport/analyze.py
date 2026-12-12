"""Run KataGo over every position of a game and store a compact per-position record
(schema: docs/schema.md, `analysis`)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .ingest import rank_to_number
from .katago import Engine

ANALYSIS_SCHEMA_VERSION = 2   # 2: keeps the ownership map (later steps reuse it instead of asking again)
KATAGO_RULES = {"japanese", "chinese", "korean", "aga", "new-zealand", "tromp-taylor"}
TOP_N = 5


def human_profile(rank: str | None) -> str | None:
    """KataGo's human model covers rank_20k .. rank_9d; clamp weaker ranks to 20k."""
    n = rank_to_number(rank)
    if n is None:
        return None
    if n <= 0:
        return f"rank_{max(1, min(20, int(1 - n)))}k"
    return f"rank_{min(9, int(n))}d"


def policy_index(gtp: str, size: int) -> int:
    if gtp == "pass":
        return size * size
    col = "ABCDEFGHJKLMNOPQRST".index(gtp[0])
    row = int(gtp[1:])
    return (size - row) * size + col


def _policy_stats(policy: list[float] | None, idx: int) -> tuple[float | None, int | None]:
    """(probability of move idx, its rank among legal moves, 1 = top)."""
    if not policy or idx >= len(policy) or policy[idx] < 0:
        return None, None
    p = policy[idx]
    return round(p, 5), 1 + sum(1 for q in policy if q > p)


def _settled_fraction(ownership: list[float] | None) -> float | None:
    if not ownership:
        return None
    return round(sum(1 for o in ownership if abs(o) >= 0.8) / len(ownership), 3)


def build_request(game: dict[str, Any], rules_default: str, profile: str | None) -> dict[str, Any]:
    rules = (game.get("rules") or "").lower()
    req: dict[str, Any] = {
        "id": game["game_id"],
        "initialStones": [[c, v] for c in ("B", "W") for v in game["setup"][c]],
        "moves": [[m["color"], m["gtp"]] for m in game["moves"]],
        "rules": rules if rules in KATAGO_RULES else rules_default,
        "komi": game["komi"],
        "boardXSize": game["board_size"],
        "boardYSize": game["board_size"],
        "analyzeTurns": list(range(len(game["moves"]) + 1)),
        "includePolicy": True,
        "includeOwnership": True,
    }
    if game["moves"] and game["setup"]["B"] and not game["setup"]["W"] and game["moves"][0]["color"] == "W":
        req["initialPlayer"] = "W"
    if profile:
        req["overrideSettings"] = {"humanSLProfile": profile}
    return req


def compact(resp: dict[str, Any], game: dict[str, Any], human_policy: list[float] | None = None) -> dict[str, Any]:
    """One position's record. human_policy, when given, comes from a separate policy-only query at this side's rank
    (the search itself is shared by both sides of a game); otherwise from the search's own humanPrior/humanPolicy."""
    size = game["board_size"]
    if human_policy is not None:
        resp = {**resp, "humanPolicy": human_policy,
                "moveInfos": [{**m, "humanPrior": human_policy[policy_index(m["move"], size)]}
                              for m in resp.get("moveInfos", []) if policy_index(m["move"], size) < len(human_policy)]}
    t = resp["turnNumber"]
    root = resp.get("rootInfo", {})
    infos = sorted(resp.get("moveInfos", []), key=lambda m: m.get("order", 99))
    out: dict[str, Any] = {
        "turn": t,
        "winrate_b": round(root.get("winrate", 0.5), 4),
        "score_lead_b": round(root.get("scoreLead", 0.0), 2),
        "visits": root.get("visits"),
        "settled_fraction": _settled_fraction(resp.get("ownership")),
        "ownership": [round(v, 3) for v in resp.get("ownership") or []],
        "top_moves": [
            {
                "move": m["move"],
                "visits": m.get("visits"),
                "winrate_b": round(m.get("winrate", 0.0), 4),
                "score_lead_b": round(m.get("scoreLead", 0.0), 2),
                "prior": round(m.get("prior", 0.0), 4),
                "human_prior": round(m["humanPrior"], 4) if "humanPrior" in m else None,
                "pv": m.get("pv", [])[:8],
            }
            for m in infos[:TOP_N]
        ],
    }
    if t < len(game["moves"]):
        played = game["moves"][t]["gtp"]
        idx = policy_index(played, size)
        p, r = _policy_stats(resp.get("policy"), idx)
        hp, hr = _policy_stats(resp.get("humanPolicy"), idx)
        searched = next((m for m in infos if m["move"] == played), None)
        human_best = None
        if resp.get("humanPolicy"):
            hpol = resp["humanPolicy"]
            j = max(range(len(hpol)), key=lambda k: hpol[k])
            human_best = {"index": j, "prob": round(hpol[j], 4)}
        out["played"] = {
            "move": played,
            "prior": p, "prior_rank": r,
            "human_prior": hp, "human_prior_rank": hr,
            "human_top_prob": human_best["prob"] if human_best else None,
            "searched": bool(searched),
            "winrate_b": round(searched["winrate"], 4) if searched else None,
            "score_lead_b": round(searched["scoreLead"], 2) if searched else None,
            "visits": searched.get("visits") if searched else None,
        }
    return out


def human_policy_request(game: dict[str, Any], rules_default: str, profile: str, qid: str) -> dict[str, Any]:
    """Policy only (one visit) at every turn, for the human-style move probabilities at one rank."""
    req = build_request(game, rules_default, profile)
    req.update(id=qid, maxVisits=1, includeOwnership=False)
    return req


def analyze_games(games: list[dict[str, Any]], engine: Engine, meta: dict[str, Any],
                  rules_default: str, out_dir: Path, write_json) -> None:
    """Analyse each game. Both sides of a shared game (same base_game_id) share one search; each side then only adds
    a cheap policy-only pass for the human-style probabilities at its own rank."""
    out_dir.mkdir(parents=True, exist_ok=True)
    groups: dict[str, list[dict[str, Any]]] = {}
    for g in games:
        groups.setdefault(g.get("base_game_id", g["game_id"]), []).append(g)
    pending = []
    for base, sides in groups.items():
        shared = len(sides) > 1
        profiles = [human_profile(g["me"]["rank"]) if engine.has_human else None for g in sides]
        req = build_request(sides[0], rules_default, None if shared else profiles[0])
        req["id"] = f"{base}-search"
        engine.submit(req)
        if shared:
            for g, prof in zip(sides, profiles):
                if prof:
                    engine.submit(human_policy_request(g, rules_default, prof, f"{g['game_id']}-human"))
        pending.append((sides, profiles, shared, req["id"]))
    for sides, profiles, shared, qid in pending:
        t0 = time.time()
        n = len(sides[0]["moves"]) + 1
        resps = engine.wait(qid, n)
        for g, prof in zip(sides, profiles):
            hp = ([r.get("humanPolicy") for r in engine.wait(f"{g['game_id']}-human", n)]
                  if shared and prof else [None] * n)
            record = {
                "schema_version": ANALYSIS_SCHEMA_VERSION,
                "game_id": g["game_id"],
                "engine": {**meta, "human_profile": prof},
                "analyzed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "positions": [compact(r, g, h) for r, h in zip(resps, hp)],
            }
            write_json(out_dir / f"{g['game_id']}.json", record)
        print(f"  analysed {sides[0]['source']['filename']} ({len(sides[0]['moves'])} moves"
              f"{', both sides' if shared else ''}) {time.time()-t0:.0f}s", flush=True)
