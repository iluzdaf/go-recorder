"""Second KataGo pass with ownership, for the positions around your costliest moves.

The first pass (analyze.py) keeps only compact numbers. Kifu-Sensei's Tier 2 detectors
(group settledness, area choice, local swing, sente/gote) need the full ownership map and
candidate list for the position before AND after a move, so this pass re-analyses just
those positions and stores KataGo's own field names (rootInfo / moveInfos / ownership).
Detectors refuse data under 100 visits, so this pass uses more.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .analyze import KATAGO_RULES
from .katago import Engine

DEEP_SCHEMA_VERSION = 1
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


def select_turns(game: dict[str, Any], move_rows: list[dict[str, Any]]) -> list[int]:
    turns: set[int] = set(snapshot_turns(game, move_rows))
    for r in move_rows:
        if (r["is_me"] and r["point_loss"] >= MIN_LOSS) or is_control(r):
            turns |= {r["move_number"] - 1, r["move_number"]}  # before and after the move
    return sorted(t for t in turns if 0 <= t <= len(game["moves"]))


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
    jobs = []
    for g in games:
        path = out_dir / f"{g['game_id']}.json"
        have = json.loads(path.read_text())["turns"] if path.exists() else {}
        turns = [t for t in select_turns(g, rows_by_game.get(g["game_id"], [])) if str(t) not in have]
        if not turns:
            continue
        rules = (g.get("rules") or "").lower()
        req = {
            "id": "deep-" + g["game_id"],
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
        jobs.append((g, req, len(turns), have))
    total = sum(j[2] for j in jobs)
    print(f"Deep pass: {total} positions in {len(jobs)} games at {DEEP_VISITS} visits")
    done = 0
    for g, req, n, have in jobs:
        t0 = time.time()
        resps = engine.wait(req["id"], n)
        write_json(out_dir / f"{g['game_id']}.json", {
            "schema_version": DEEP_SCHEMA_VERSION,
            "game_id": g["game_id"],
            "engine": {**meta, "max_visits": DEEP_VISITS},
            "turns": {**have, **{str(r["turnNumber"]): _slim(r) for r in resps}},
        })
        done += n
        print(f"  deep {g['source']['filename']} ({n} positions, {done}/{total}) {time.time()-t0:.0f}s", flush=True)
