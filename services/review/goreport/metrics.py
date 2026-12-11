"""Derive per-move evaluations from a game + its analysis (schema: docs/schema.md, `move_eval`)."""

from __future__ import annotations

from typing import Any

MOVE_EVAL_SCHEMA_VERSION = 1

# Point-loss bands (points lost vs KataGo's best play).
CLASS_BANDS = [
    (0.5, "best"),
    (2.0, "good"),
    (5.0, "inaccuracy"),
    (10.0, "mistake"),
    (float("inf"), "blunder"),
]

# Human-model thresholds, at the player's rank profile.
FINDABLE = 0.10      # best move has >=10% human probability: a player of your rank often finds it
OUT_OF_REACH = 0.03  # best move <3%: rarely found at your rank
HABIT = 0.20         # your move had >=20% human probability: a typical move at your rank

SETTLED_ENDGAME = 0.55


def opening_cut(size: int) -> int:
    return {9: 10, 13: 24}.get(size, 50 if size == 19 else round(0.14 * size * size))


def classify(loss: float) -> str:
    for limit, name in CLASS_BANDS:
        if loss <= limit:
            return name
    return "blunder"


def phase_of(move_number: int, size: int, settled_before: float | None) -> str:
    if move_number <= opening_cut(size):
        return "opening"
    if settled_before is not None and settled_before >= SETTLED_ENDGAME:
        return "endgame"
    return "middlegame"


def rank_relative(loss: float, best_hp: float | None, played_hp: float | None, is_best: bool) -> str | None:
    """Judge the move against what a player of your rank would do (needs the human model)."""
    if best_hp is None:
        return None
    if is_best or loss <= 0.5:
        return "above_rank_find" if best_hp < OUT_OF_REACH else "solid"
    if loss <= 2.0:
        return "ok"
    if best_hp >= FINDABLE:
        return "missed_findable"          # you could reasonably have found it: study these first
    if played_hp is not None and played_hp >= HABIT:
        return "rank_typical_error"       # the natural move at your rank, but wrong: a habit to fix
    if best_hp < OUT_OF_REACH:
        return "beyond_rank"              # the right move is rarely found at your rank
    return "missed"


def evaluate_game(game: dict[str, Any], analysis: dict[str, Any]) -> list[dict[str, Any]]:
    pos = {p["turn"]: p for p in analysis["positions"]}
    size = game["board_size"]
    me = game["me"]["color"]
    rows = []
    for i, m in enumerate(game["moves"]):
        before, after = pos.get(i), pos.get(i + 1)
        if not before or not after:
            continue
        sign = 1 if m["color"] == "B" else -1
        wr_b, wr_a = before["winrate_b"], after["winrate_b"]
        if sign < 0:
            wr_b, wr_a = 1 - wr_b, 1 - wr_a
        lead_b = sign * before["score_lead_b"]
        lead_a = sign * after["score_lead_b"]
        raw = lead_b - lead_a
        loss = max(0.0, raw)
        top = before["top_moves"][0] if before["top_moves"] else None
        played = before.get("played", {})
        is_best = bool(top and top["move"] == m["gtp"])
        if is_best:
            loss = 0.0
        best_hp = top.get("human_prior") if top else None
        rows.append({
            "schema_version": MOVE_EVAL_SCHEMA_VERSION,
            "game_id": game["game_id"],
            "date": game["date"],
            "board_size": size,
            "move_number": m["move_number"],
            "color": m["color"],
            "player": game["players"][m["color"]]["name"],
            "is_me": m["color"] == me,
            "move": m["gtp"],
            "position_before": m["position_before"],
            "phase": phase_of(m["move_number"], size, before.get("settled_fraction")),
            "winrate_before": round(wr_b, 4),
            "winrate_after": round(wr_a, 4),
            "winrate_loss": round(max(0.0, wr_b - wr_a), 4),
            "lead_before": round(lead_b, 2),
            "lead_after": round(lead_a, 2),
            "point_loss": round(loss, 2),
            "point_delta_raw": round(raw, 2),
            "classification": classify(loss),
            "best_move": top["move"] if top else None,
            "best_pv": top["pv"] if top else [],
            "is_best": is_best,
            "policy_prior": played.get("prior"),
            "policy_rank": played.get("prior_rank"),
            "human_prob": played.get("human_prior"),
            "human_rank": played.get("human_prior_rank"),
            "best_human_prob": best_hp,
            "rank_relative": rank_relative(loss, best_hp, played.get("human_prior"), is_best),
        })
    return rows


def turning_points(rows: list[dict[str, Any]], threshold: float = 0.20) -> list[dict[str, Any]]:
    """Moves that swung the game: big win-probability drops, flagging when the lead changed hands."""
    out = []
    for r in rows:
        if r["winrate_loss"] >= threshold:
            out.append({**r, "flipped": r["winrate_before"] >= 0.5 > r["winrate_after"]})
    return out
