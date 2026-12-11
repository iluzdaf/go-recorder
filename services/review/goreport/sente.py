"""Sente and gote: the moves where you gave away the initiative, or didn't take it.

A move is sente when it threatens something: if the opponent plays elsewhere, the follow-up next to it is clearly
bigger than the best move elsewhere. We measure that directly with a threat test:

    after the move, let the opponent pass; then compare the mover's best move anywhere with their best move
    at least LOCAL+1 lines away from the move (KataGo's avoidMoves). The difference is the move's threat.

A threat of SENTE points or more means the opponent has to answer; under CALM it can be left alone.

Three kinds of moment, each needing 2+ points lost on KataGo's count:
- answered: the opponent's move didn't threaten much, you answered right next to it (within ANSWER lines) anyway, and the
  better move was elsewhere (FAR lines or more away, as the style slider's "plays elsewhere"). You followed them and they kept the initiative. (Same distance as the style slider: report_style.FAR.)
- ignored: the opponent's move threatened something, you played elsewhere, and the better move was to answer it.
- gote: you played a move nothing had to answer (they took the next big point), while the better move was sente:
  it threatened something, so they would have had to answer and you'd have played the next big point.

Per game: the costliest moment of each kind first, then the next costliest, up to TOP. Results are cached in
data/sente/<game_id>.json. Cost is one or two short KataGo searches per checked move, ~20-40 s a game.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .analyze import KATAGO_RULES
from .playouts import Position, ask
from .report_style import FAR, _dist

SENTE_SCHEMA_VERSION = 1
VISITS = 100        # per threat test search
ANSWER = 2          # your move within this distance of theirs counts as answering it
LOCAL = 3           # a follow-up within this distance of the move counts as "next to it"
SENTE = 4.0         # threat (points) from which the move must be answered
PV_SENTE = 1.0      # a smaller threat is enough when KataGo's own line answers the move and plays elsewhere
CALM = 2.0          # threat (points) under which the move can be left alone
MIN_LOSS = 2.0      # points your move must lose to be a moment
RUN = 30            # moves apart that can still be one run of the same story
TOP = 3             # moments per game
KINDS = ("answered", "ignored", "gote")

KIND_TITLE = {
    "answered": "answered a move that could wait",
    "ignored": "left a threat unanswered",
    "gote": "ended in gote when a sente move was there",
}


def _around(v: str, size: int) -> list[str]:
    from .board import COLS
    from .report_style import _xy
    p = _xy(v)
    if not p:
        return []
    x, y = p
    return [f"{COLS[i]}{j}" for i in range(max(0, x - LOCAL), min(size, x + LOCAL + 1))
            for j in range(max(1, y - LOCAL), min(size, y + LOCAL) + 1)]


def threat_requests(game: dict[str, Any], moves: list[list[str]], rules: str) -> tuple[dict, dict]:
    """Two requests for the threat of the last move in `moves`: the opponent passes, then (a) the mover's best move
    anywhere and (b) their best move away from the last move."""
    mover, v = moves[-1]
    opp = "W" if mover == "B" else "B"
    pos = Position(game, moves + [[opp, "pass"]], rules)
    free = pos.request(VISITS, overrideSettings={"analysisPVLen": 6})
    away = pos.request(VISITS, avoidMoves=[{"player": mover, "moves": _around(v, game["board_size"]), "untilDepth": 1}])
    return free, away


def threat_result(free: dict, away: dict, mover: str) -> dict[str, Any]:
    s = 1 if mover == "B" else -1
    best = lambda r: sorted(r.get("moveInfos", []), key=lambda x: x.get("order", 99))  # noqa: E731
    f, a = best(free), best(away)
    if not f or not a:
        return {"threat": 0.0, "follow_up": None, "line": []}
    return {"threat": round(max(0.0, s * (f[0]["scoreLead"] - a[0]["scoreLead"])), 1),
            "follow_up": f[0]["move"], "line": f[0]["pv"][:6], "best_away": a[0]["move"]}


def pv_sente(pv: list[str]) -> bool:
    """KataGo's own line after the better move is sente: the opponent answers next to it, then you play elsewhere."""
    if len(pv) < 3:
        return False
    d1, d2 = _dist(pv[1], pv[0]), _dist(pv[2], pv[0])
    return d1 is not None and d2 is not None and d1 <= 2 and d2 >= FAR


def screen(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Your costly moves that might be one of the three kinds, from the move rows alone (no KataGo)."""
    by = {r["move_number"]: r for r in rows}
    out = []
    for r in rows:
        if not r["is_me"] or r["move"] == "pass" or r["is_best"] or not r["best_move"] or r["point_loss"] < MIN_LOSS:
            continue
        n = r["move_number"]
        last = by.get(n - 1, {}).get("move")
        nxt = by.get(n + 1, {}).get("move")
        d, db = _dist(r["move"], last), _dist(r["best_move"], last)
        if d is not None and db is not None and d <= ANSWER and db >= FAR:
            out.append({**r, "kind": "answered", "last": last})
        if d is not None and db is not None and d >= FAR and db <= LOCAL:
            out.append({**r, "kind": "ignored", "last": last})
        if nxt and (_dist(nxt, r["move"]) or 0) >= FAR and r["best_move"] != "pass":
            out.append({**r, "kind": "gote", "last": last, "next": nxt})
    return out


def same_story(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Two moments of the same kind within RUN moves whose better moves are close together."""
    d = _dist(a["best_move"], b["best_move"])
    return a["kind"] == b["kind"] and abs(a["move_number"] - b["move_number"]) <= RUN and d is not None and d <= LOCAL


def run_sente_game(engine, game: dict[str, Any], rows: list[dict[str, Any]], analysis: dict[str, Any],
                   rules_default: str, log=print) -> dict[str, Any]:
    me = game["me"]["color"]
    rules = (game.get("rules") or "").lower()
    rules = rules if rules in KATAGO_RULES else rules_default
    moves = [[m["color"], m["gtp"]] for m in game["moves"]]
    t0 = time.time()
    cands = screen(rows)
    # threat tests: the opponent's last move (answered, ignored); your move and the better move (gote)
    tests: dict[tuple, list[list[str]]] = {}
    for c in cands:
        n = c["move_number"]
        if c["kind"] in ("answered", "ignored") and n >= 2 and moves[n - 2][1] != "pass":
            tests[("opp", n)] = moves[:n - 1]
        if c["kind"] == "gote":
            tests[("you", n)] = moves[:n]
            tests[("best", n)] = moves[:n - 1] + [[me, c["best_move"]]]
    keys = list(tests)
    reqs = [rq for k in keys for rq in threat_requests(game, tests[k], rules)]
    resps = ask(engine, reqs) if reqs else []
    res = {k: threat_result(resps[2 * i], resps[2 * i + 1], tests[k][-1][0]) for i, k in enumerate(keys)}
    log(f"    sente: {len(cands)} candidates, {len(keys)} threat tests ({time.time() - t0:.0f}s)")

    pos = {p["turn"]: p for p in analysis["positions"]}
    scored = []
    for c in cands:
        n, k = c["move_number"], c["kind"]
        m = {"move_number": n, "move": c["move"], "kind": k, "phase": c["phase"], "point_loss": c["point_loss"],
             "best_move": c["best_move"], "best_pv": c["best_pv"], "last": c.get("last")}
        if k in ("answered", "ignored"):
            t = res.get(("opp", n))
            if not t:
                continue
            m["their_threat"] = t
            ok = t["threat"] < CALM if k == "answered" else t["threat"] >= SENTE
            # what happens after your move: KataGo's line from the position after it (for 'ignored': the follow-up)
            after = pos.get(n, {}).get("top_moves") or []
            m["after_line"] = after[0]["pv"][:6] if after else []
        else:
            you, best = res.get(("you", n)), res.get(("best", n))
            if not you or not best:
                continue
            m["your_threat"], m["best_threat"] = you, best
            m["after_line"] = [x[1] for x in moves[n:n + 3]]       # what really happened: they took sente
            m["pv_sente"] = pv_sente(c["best_pv"])
            ok = you["threat"] < CALM and (best["threat"] >= SENTE or (m["pv_sente"] and best["threat"] >= PV_SENTE))
        m["fits"] = ok
        scored.append(m)

    kept: list[dict[str, Any]] = []
    fits = sorted((m for m in scored if m["fits"]), key=lambda m: -m["point_loss"])
    for m in fits:                                    # a run of moves with the same bigger move is one story
        m["run"] = [x["move_number"] for x in fits if same_story(x, m)]

    def free(m):
        return all(x["move_number"] != m["move_number"] and not same_story(x, m) for x in kept)
    for k in KINDS:                                   # the costliest of each kind first
        m = next((m for m in fits if m["kind"] == k), None)
        if m and len(kept) < TOP and free(m):
            kept.append(m)
    for m in fits:                                    # then fill up by cost
        if len(kept) >= TOP:
            break
        if free(m):
            kept.append(m)
    kept.sort(key=lambda m: m["move_number"])
    log(f"    {len(kept)} sente moments ({time.time() - t0:.0f}s)")
    return {"schema_version": SENTE_SCHEMA_VERSION, "game_id": game["game_id"],
            "settings": {"visits": VISITS, "local": LOCAL, "sente": SENTE, "calm": CALM, "far": FAR},
            "checked": scored, "moments": kept}


def run_sente(cfg, root: Path, games: list[dict[str, Any]], force: bool = False, log=print) -> None:
    from .cli import write_json
    from .katago import Engine

    data = root / cfg["paths"]["data_dir"]
    out = data / "sente"

    def stale(g):
        f = out / f"{g['game_id']}.json"
        return not f.exists() or json.loads(f.read_text()).get("schema_version") != SENTE_SCHEMA_VERSION
    todo = [g for g in games if (force or stale(g)) and (data / "analysis" / f"{g['game_id']}.json").exists()]
    if not todo:
        return
    rows_all: dict[str, list[dict[str, Any]]] = {}
    for line in (data / "derived" / "moves.jsonl").open():
        r = json.loads(line)
        rows_all.setdefault(r["game_id"], []).append(r)
    k = cfg["katago"]
    log(f"Sente and gote for {len(todo)} game(s)")
    engine = Engine(k["binary"], Path(k["config"]), Path(k["model"]), VISITS)
    try:
        for g in todo:
            log(f"  {g['source']['filename']}")
            analysis = json.loads((data / "analysis" / f"{g['game_id']}.json").read_text())
            write_json(out / f"{g['game_id']}.json", run_sente_game(engine, g, rows_all.get(g["game_id"], []),
                                                                    analysis, k["rules"], log))
    finally:
        engine.close()


def load_sente(data: Path, game_id: str) -> dict[str, Any] | None:
    p = data / "sente" / f"{game_id}.json"
    return json.loads(p.read_text()) if p.exists() else None
