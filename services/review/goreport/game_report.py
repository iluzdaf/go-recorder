"""Move labels, accuracy, the turning point and the key moments of one game, and their checked-fact notes.

The app shows them from the review parts (review_parts.py).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from .ingest import rank_to_number

PHASES = ["opening", "middlegame", "endgame"]
LABELS = ["brilliant", "best", "good", "inaccuracy", "mistake", "blunder"]
BRILLIANT_RARE = 0.05      # KataGo's move is played by under 5% of players at your rank
ACCURACY_SCALE = 5.0       # move accuracy = 100 * exp(-points lost / 5): 1 pt -> 82, 2 -> 67, 5 -> 37, 10 -> 14
CONTESTED = (0.10, 0.90)


def thresholds_for(rank: str | None, override: list[float] | None = None) -> tuple[float, float, float]:
    """Points lost for Inaccuracy, Mistake, Blunder. Stronger players get tighter limits."""
    if override:
        return tuple(override)  # type: ignore[return-value]
    n = rank_to_number(rank) if rank else None   # 30k -> -29, 1k -> 0, 1d -> 1
    if n is None or n <= -9:        # 10 kyu and weaker
        return (2.0, 5.0, 10.0)
    if n <= 0:                      # single-digit kyu
        return (1.5, 3.0, 6.0)
    return (1.0, 2.0, 4.0)          # dan


def human_pick_cost(pos: dict[str, Any], color: str) -> tuple[str | None, float | None]:
    """Among KataGo's candidates, the one the human model likes best, and how many points it gives away vs KataGo's top."""
    tm = [m for m in pos.get("top_moves", []) if m.get("human_prior") is not None]
    if len(tm) < 2:
        return None, None
    s = 1 if color == "B" else -1
    pick = max(tm, key=lambda m: m["human_prior"])
    return pick["move"], round(s * (pos["top_moves"][0]["score_lead_b"] - pick["score_lead_b"]), 1)


def label_move(r: dict[str, Any], th: tuple[float, float, float], pick_cost: float | None) -> str:
    loss = r["point_loss"]
    if (r["is_best"] and r["best_human_prob"] is not None and r["best_human_prob"] < BRILLIANT_RARE
            and CONTESTED[0] <= r["winrate_before"] <= CONTESTED[1] and pick_cost is not None and pick_cost >= th[0]):
        return "brilliant"
    if r["is_best"] or loss <= 0.5:
        return "best"
    if loss < th[0]:
        return "good"
    if loss < th[1]:
        return "inaccuracy"
    if loss < th[2]:
        return "mistake"
    return "blunder"


def move_accuracy(loss: float) -> float:
    return 100.0 * math.exp(-loss / ACCURACY_SCALE)


def label_game(rows: list[dict[str, Any]], analysis: dict[str, Any], th) -> list[dict[str, Any]]:
    pos = {p["turn"]: p for p in analysis["positions"]}
    out = []
    for r in rows:
        p = pos.get(r["move_number"] - 1, {})
        pick, cost = human_pick_cost(p, r["color"]) if p else (None, None)
        out.append({**r, "label": label_move(r, th, cost), "accuracy": move_accuracy(r["point_loss"]),
                    "human_pick": pick, "human_pick_cost": cost})
    return out


def my_winrates(rows: list[dict[str, Any]]) -> list[tuple[int, float]]:
    """(turn, your win chance) for every position: turn k = after k moves."""
    pts = []
    for r in rows:
        wr = r["winrate_before"] if r["is_me"] else 1 - r["winrate_before"]
        pts.append((r["move_number"] - 1, wr))
    if rows:
        last = rows[-1]
        pts.append((last["move_number"], last["winrate_after"] if last["is_me"] else 1 - last["winrate_after"]))
    return pts


def decisive_move(rows: list[dict[str, Any]]) -> tuple[str, dict[str, Any] | None]:
    """('lost', row) the move after which your win chance went below 50% and stayed there;
    ('won', row) the move after which it went above 50% and stayed there; ('steady', None) if it never crossed."""
    wr = my_winrates(rows)
    if not wr:
        return "steady", None
    final_good = wr[-1][1] >= 0.5
    # last position on the other side of 50%
    last_other = None
    for i, (_, w) in enumerate(wr):
        if (w >= 0.5) != final_good:
            last_other = i
    if last_other is None or last_other == len(wr) - 1:
        return "steady", None
    turn = wr[last_other][0]
    row = next((r for r in rows if r["move_number"] == turn + 1), None)
    if row is None:
        return "steady", None
    if not final_good and not row["is_me"]:
        # Your win chance can only fall on your own move, unless KataGo's earlier estimate was off. Blame your
        # costliest move among the few just before.
        near = [r for r in rows if r["is_me"] and turn - 4 <= r["move_number"] <= turn + 2]
        if near:
            row = max(near, key=lambda r: r["winrate_loss"])
    return ("won" if final_good else "lost"), row
TURN_MIN_SWING = 0.15                       # a turning point moves your win chance by at least this much ...
TURN_SKIP = {19: 30, 13: 16, 9: 8}          # ... and comes after these opening moves (by board size)


def real_turning_point(rows: list[dict[str, Any]], size: int) -> tuple[str, dict[str, Any] | None, bool]:
    """(outcome, move, gradual): the decisive move only when it was a real swing after the early opening.
    `gradual` is True when the lead changed for good but no single move did it."""
    outcome, dec = decisive_move(rows)
    if dec is None:
        return outcome, None, False
    swing = abs(dec["winrate_before"] - dec["winrate_after"])
    if dec["move_number"] <= TURN_SKIP.get(size, max(8, size + size // 2)) or swing < TURN_MIN_SWING:
        return outcome, None, True
    return outcome, dec, False


def biggest_swing(mine: list[dict[str, Any]], at_least: float = 0.25) -> dict[str, Any] | None:
    """Your move that dropped your win chance the most (for games you won anyway, or never lost the lead)."""
    r = max(mine, key=lambda r: r["winrate_loss"], default=None)
    return r if r and r["winrate_loss"] >= at_least else None


def biggest_by_phase(mine: list[dict[str, Any]]) -> dict[str, dict[str, Any] | None]:
    out = {}
    for ph in PHASES:
        rs = [r for r in mine if r["phase"] == ph]
        live = [r for r in rs if CONTESTED[0] <= r["winrate_before"] <= CONTESTED[1]]
        pool = live if live and max(r["point_loss"] for r in live) >= 2 else rs
        best = max(pool, key=lambda r: r["point_loss"]) if pool else None
        out[ph] = best if best and best["point_loss"] >= 2 else None
    return out


def ensure_notes(data: Path, game: dict[str, Any], rows: list[dict[str, Any]], key_rows: list[dict[str, Any]],
                 cfg: dict[str, Any], write: bool, suffix: str = "") -> tuple[dict, dict]:
    """Checked facts for each key moment (needs the deep pass); explanations written by Claude if `write`."""
    from .coach import coach_facts
    from .coach_writer import claude_cli, write_notes

    gid = game["game_id"]
    pats_path = data / "derived" / "patterns.jsonl"
    pats = {}
    if pats_path.exists():
        for line in pats_path.open():
            p = json.loads(line)
            if p["game_id"] == gid:
                pats[(gid, p["move_number"])] = p
    uniq = list({r["move_number"]: r for r in key_rows if r["point_loss"] >= 2}.values())
    facts = coach_facts(rows, pats, {gid: game}, uniq, data / "deep") if uniq else []
    facts_by = {f["move_number"]: f for f in facts}
    usable = [f for f in facts if f["confirmed_loss_200_visits"] is not None
              and f["confirmed_loss_200_visits"] >= 0.6 * f["point_loss"]]
    notes_path = data / "derived" / "game_notes" / f"{gid}{suffix}.json"
    notes_path.parent.mkdir(parents=True, exist_ok=True)
    if not notes_path.exists() and not suffix:   # reuse explanations already written for this game
        cn = data / "derived" / "coach_notes.json"
        seed = [n for n in json.loads(cn.read_text()) if n["game_id"] == gid] if cn.exists() else []
        notes_path.write_text(json.dumps(seed, ensure_ascii=False, indent=1))
    if not notes_path.exists():
        notes_path.write_text("[]")
    notes = {n["move_number"]: n for n in json.loads(notes_path.read_text())}
    if write and usable:
        c = cfg.get("coach", {})
        try:
            runner = claude_cli(c.get("model"))
            got = write_notes(usable, notes_path, runner, f"Claude ({c.get('model') or 'default model'}) via the pipeline")
            notes = {n["move_number"]: n for n in got}
        except Exception as e:  # noqa: BLE001
            print(f"  couldn't write explanations ({e}); showing the ones already cached")
    return facts_by, notes


def _game_patterns(data: Path, gid: str) -> dict[int, dict[str, Any]]:
    """Board-check signals (patterns.py) for each move of one game."""
    p = data / "derived" / "patterns.jsonl"
    out = {}
    if p.exists():
        for line in p.open():
            if f'"{gid}"' in line:
                r = json.loads(line)
                if r["game_id"] == gid:
                    out[r["move_number"]] = r
    return out


def corner_side_center(game: dict[str, Any], r: dict[str, Any]) -> dict[str, Any] | None:
    """Corner, side, center for one of your opening moves (proverb.py), None outside the opening or on 9x9."""
    from .board import replay
    from .proverb import applies, check

    n = game["board_size"]
    if r["phase"] != "opening" or not applies(n):
        return None
    for k, (b, _) in enumerate(replay(n, game["setup"], game["moves"])):
        if k == r["move_number"] - 1:
            return check([rc for _, rc in b.list_occupied_points()], n, r["move"], r["best_move"])
    return None


def already_decided(rows: list[dict[str, Any]], r: dict[str, Any]) -> bool:
    """Outside the contested band, and the side ahead then stays ahead to the end (a lead later thrown away wasn't decided)."""
    if CONTESTED[0] <= r["winrate_before"] <= CONTESTED[1]:
        return False
    ahead = r["winrate_before"] > 0.5  # the mover is ahead
    me = r["is_me"]
    for x in rows:
        if x["move_number"] < r["move_number"]:
            continue
        mine = x["winrate_after"] if x["is_me"] == me else 1 - x["winrate_after"]
        if (mine > 0.5) != ahead:
            return False
    return True

