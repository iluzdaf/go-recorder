"""Ownership and candidates for the positions the later steps look at closely, in KataGo's own field names
(rootInfo / moveInfos / ownership).

Kifu-Sensei's Tier 2 detectors (group settledness, area choice, local swing, sente/gote) and the game summary need the
ownership map and candidate list before AND after a move. The first pass (analyze.py, 100 visits) already has those
for every position, so most turns are copied from it. Only the positions around your costly moves get a second, deeper
search (DEEP_VISITS): it confirms how costly the move was ("confirmed_loss_200_visits") and gives longer lines. Both
sides of a shared game share that search.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .analyze import KATAGO_RULES
from .katago import Engine

DEEP_SCHEMA_VERSION = 2
DEEP_VISITS = 200
MIN_LOSS = 2.0  # your moves losing at least this many points get the deep pass
# A fixed random share of your good moves (lost < 1 point, game undecided) also gets it, as the
# comparison group: without it, "half your costly moves were played in a smaller area" can't be
# told apart from "half of all your moves are".
CONTROL_SHARE = 0.35
CONTROL_MAX_LOSS = 1.0


def is_control(r: dict[str, Any]) -> bool:
    import hashlib
    if not (r["is_me"] and r["point_loss"] < CONTROL_MAX_LOSS and 0.1 <= r["winrate_before"] <= 0.9):
        return False
    h = int(hashlib.sha1(f"{r['game_id']}:{r['move_number']}".encode()).hexdigest()[:8], 16)
    return h / 0xFFFFFFFF < CONTROL_SHARE


SNAPSHOT_EVERY = 25   # ownership every this many moves, for the game summary's story (who built what, where it turned)


def snapshot_turns(game: dict[str, Any], move_rows: list[dict[str, Any]]) -> list[int]:
    """Positions whose ownership tells the story of the game: every SNAPSHOT_EVERY moves, the end of the opening,
    the start of the endgame and the final position."""
    n = len(game["moves"])
    turns = set(range(SNAPSHOT_EVERY, n, SNAPSHOT_EVERY)) | {n}
    op = [r["move_number"] for r in move_rows if r["phase"] == "opening"]
    en = [r["move_number"] - 1 for r in move_rows if r["phase"] == "endgame"]
    if op:
        turns.add(max(op))
    if en:
        turns.add(min(en))
    return sorted(t for t in turns if 0 < t <= n)


def costly_turns(game: dict[str, Any], move_rows: list[dict[str, Any]]) -> list[int]:
    """Positions before and after your costly moves: these get the deeper search."""
    turns = {t for r in move_rows if r["is_me"] and r["point_loss"] >= MIN_LOSS for t in (r["move_number"] - 1, r["move_number"])}
    return sorted(t for t in turns if 0 <= t <= len(game["moves"]))


def select_turns(game: dict[str, Any], move_rows: list[dict[str, Any]]) -> list[int]:
    turns: set[int] = set(snapshot_turns(game, move_rows)) | set(costly_turns(game, move_rows))
    for r in move_rows:
        if is_control(r):
            turns |= {r["move_number"] - 1, r["move_number"]}  # before and after the move
    return sorted(t for t in turns if 0 <= t <= len(game["moves"]))


def from_first_pass(pos: dict[str, Any]) -> dict[str, Any] | None:
    """A first-pass position (analyze.compact) in the deep pass's format, or None if it has no ownership."""
    if not pos.get("ownership"):
        return None
    return {
        "rootInfo": {"visits": pos.get("visits"), "winrate": pos["winrate_b"], "scoreLead": pos["score_lead_b"]},
        "moveInfos": [{"move": m["move"], "order": i, "visits": m.get("visits"), "winrate": m["winrate_b"],
                       "scoreLead": m["score_lead_b"], "prior": m.get("prior"), "pv": m.get("pv", [])}
                      for i, m in enumerate(pos.get("top_moves", []))],
        "ownership": pos["ownership"],
    }


def _slim(resp: dict[str, Any]) -> dict[str, Any]:
    root = resp.get("rootInfo", {})
    return {
        "rootInfo": {k: root[k] for k in ("visits", "winrate", "scoreLead") if k in root},
        "moveInfos": [
            {k: m[k] for k in ("move", "order", "visits", "winrate", "scoreLead", "prior", "pv") if k in m}
            for m in resp.get("moveInfos", [])[:10]
        ],
        "ownership": [round(v, 3) for v in resp.get("ownership", [])],
    }


def run_deep(games: list[dict[str, Any]], rows_by_game: dict[str, list[dict[str, Any]]],
             engine: Engine, rules_default: str, out_dir: Path, write_json, meta: dict[str, Any]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    analysis_dir = out_dir.parent / "analysis"
    plans = []   # (game, turns it needs, turns already stored, turns copied from the first pass)
    for g in games:
        path = out_dir / f"{g['game_id']}.json"
        have = json.loads(path.read_text())["turns"] if path.exists() else {}
        rows = rows_by_game.get(g["game_id"], [])
        need = [t for t in select_turns(g, rows) if str(t) not in have]
        if not need:
            continue
        ap = analysis_dir / f"{g['game_id']}.json"
        first = {p["turn"]: p for p in json.loads(ap.read_text())["positions"]} if ap.exists() else {}
        deep = set(costly_turns(g, rows))
        copied = {str(t): c for t in need if t not in deep and (c := from_first_pass(first.get(t, {})))}
        plans.append((g, [t for t in need if str(t) not in copied], have, copied))
    # one deeper search per shared game, for every turn either side needs
    groups: dict[str, list] = {}
    for plan in plans:
        groups.setdefault(plan[0].get("base_game_id", plan[0]["game_id"]), []).append(plan)
    jobs = []
    for base, members in groups.items():
        turns = sorted({t for _, ts, _, _ in members for t in ts})
        if not turns:
            jobs.append((members, None, 0))
            continue
        g = members[0][0]
        rules = (g.get("rules") or "").lower()
        req = {
            "id": "deep-" + base,
            "initialStones": [[c, v] for c in ("B", "W") for v in g["setup"][c]],
            "moves": [[m["color"], m["gtp"]] for m in g["moves"]],
            "rules": rules if rules in KATAGO_RULES else rules_default,
            "komi": g["komi"],
            "boardXSize": g["board_size"], "boardYSize": g["board_size"],
            "analyzeTurns": turns,
            "maxVisits": DEEP_VISITS,
            "includeOwnership": True,
            "overrideSettings": {"analysisPVLen": 15},
        }
        if g["moves"] and g["setup"]["B"] and not g["setup"]["W"] and g["moves"][0]["color"] == "W":
            req["initialPlayer"] = "W"
        engine.submit(req)
        jobs.append((members, req, len(turns)))
    total = sum(j[2] for j in jobs)
    print(f"Deep pass: {total} positions in {len(jobs)} games at {DEEP_VISITS} visits"
          f" ({sum(len(p[3]) for p in plans)} more copied from the first pass)")
    done = 0
    for members, req, n in jobs:
        t0 = time.time()
        searched = {str(r["turnNumber"]): _slim(r) for r in engine.wait(req["id"], n)} if req else {}
        for g, turns, have, copied in members:
            write_json(out_dir / f"{g['game_id']}.json", {
                "schema_version": DEEP_SCHEMA_VERSION,
                "game_id": g["game_id"],
                "engine": {**meta, "max_visits": DEEP_VISITS},
                "turns": {**have, **copied, **{str(t): searched[str(t)] for t in turns}},
            })
        done += n
        print(f"  deep {members[0][0]['source']['filename']} ({n} positions, {done}/{total}) {time.time()-t0:.0f}s",
              flush=True)
