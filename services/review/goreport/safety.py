"""Keep my groups safe: the moves where you left one of your groups weak.

KataGo ranks moves by points with perfect play from both sides afterwards. A group left weak often costs nothing
on that count, because KataGo assumes you defend it later. At 20 kyu that defence often doesn't come, so the group
dies. This module gives every move a second score, its risk at 20k:

    risk = (how often the group dies in 20k-vs-20k playouts after your move
            - how often it dies after the safe move) x what the group is worth

Steps, per game (results cached in data/safety/<game_id>.json):
1. Ownership pass: a short KataGo search with ownership on every position (cheap).
2. Screen: for each of your moves, your groups that look unsafe on the board or on the ownership map (ownership
   dropped, a cutting point left open, few liberties). Only the best ~14 positions go on.
3. Playouts (playouts.py): 20k-vs-20k from the position after your move and after the safe move, scored by
   KataGo's ownership at the end.
4. Moments: one per weak group (the move with the highest risk for it), top 3 per game.

Two more kinds of moment use the same playouts, at most one of each per game:
- missed attack: you played away from a weak enemy group when a good move next to it was there; scored by how much
  more often the enemy group dies after that move than after yours, times its worth.
- overcautious: you defended a group that already looked safe, the best move was elsewhere, and the group still
  rarely dies at 20k after the move elsewhere; scored by the points the defence gave away.

Each moment also stores the attack: the opponent move that most often starts the group's death in the playouts,
and KataGo's line after it, so the explanation can show how the group gets into trouble.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .analyze import KATAGO_RULES, human_profile
from .board import COLS, gtp_to_rc, replay
from .coach import chains
from .playouts import Position, ask, evaluate, gtp_to_idx, play_out

SAFETY_SCHEMA_VERSION = 5
OWN_VISITS = 40          # ownership pass
EVAL_VISITS = 40         # scoring the end of each playout
LINE_VISITS = 200        # the attack line and the safe line
ROUND = 8                # playouts per position (after your move, after the safe move) in each round
MAX_PLAYOUTS = 48        # per position: a spot stops early once its answer is clear (see decided)
Z = 2.0                  # how sure "clear" is, in standard errors
DEPTH = 30               # moves per playout
MAX_SCREENED = 14        # positions per game that get playouts
MIN_STONES = 3           # smaller groups are left out
TOP = 3                  # moments kept per game
MIN_RISK = 3.0           # points at risk, below this a moment isn't worth showing
MIN_EXTRA_DEATHS = 0.15  # the group must die this much more often after your move than after the safe move
FIX_SLACK = 1.5          # a defending move within this many points of KataGo's best counts as "the safe move"
MAX_ATTACKS = 6          # missed-attack positions per game that get playouts
MAX_CAUTIOUS = 4         # overcautious positions per game that get playouts
CAUTIOUS_LOSS = 2.0      # a defensive move must lose at least this many points to count as overcautious
CAUTIOUS_SAFE = 0.15     # ... and the group must die no more often than this after the better move elsewhere
TOP_EXTRA = 1            # missed attacks and overcautious moves shown per game (each), next to the weak groups

KIND_TITLE = {
    "weakened": "left a group weak",
    "elsewhere": "played elsewhere while a group was weak",
    "missed_attack": "missed an attack on a weak group",
    "overcautious": "defended a group that was already safe",
}


# ---------- groups on the board --------------------------------------------------------

def _gtp(r: int, c: int) -> str:
    return f"{COLS[c]}{r + 1}"


def groups(board, size: int, color: str) -> list[dict[str, Any]]:
    """Your groups: chains joined when they touch diagonally and the opponent hasn't cut between them yet."""
    col = color.lower()
    chs = [(grp, libs) for c, grp, libs in chains(board, size) if c == col]
    owner = {}
    for i, (grp, _) in enumerate(chs):
        for p in grp:
            owner[p] = i
    parent = list(range(len(chs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for (r, c), i in owner.items():
        for dr, dc in ((1, 1), (1, -1)):
            q = (r + dr, c + dc)
            j = owner.get(q)
            if j is None or find(i) == find(j):
                continue
            between = [board.get(r + dr, c), board.get(r, c + dc)]
            if any(s is None for s in between):   # at least one empty point: still linked
                parent[find(i)] = find(j)
    out: dict[int, dict[str, Any]] = {}
    for i, (grp, libs) in enumerate(chs):
        g = out.setdefault(find(i), {"stones": set(), "libs": set(), "min_chain_libs": 99})
        g["stones"] |= set(grp)
        g["libs"] |= set(libs)
        g["min_chain_libs"] = min(g["min_chain_libs"], len(libs))
    return [{"stones": sorted(_gtp(r, c) for r, c in g["stones"]), "liberties": len(g["libs"]),
             "min_chain_libs": g["min_chain_libs"], "rc": g["stones"]} for g in out.values()]


def open_cuts(board, size: int, color: str, near: set[tuple[int, int]]) -> list[str]:
    """Empty points next to `near` that touch two of your chains and where an opponent stone would not be in atari:
    a cut the opponent can play right now."""
    col, opp = color.lower(), ("w" if color.lower() == "b" else "b")
    chain_of = {}
    for k, (c, grp, _) in enumerate(chains(board, size)):
        if c == col:
            for p in grp:
                chain_of[p] = k
    out = []
    cand = {(r + dr, c + dc) for r, c in near for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1))}
    for r, c in sorted(cand):
        if not (0 <= r < size and 0 <= c < size) or board.get(r, c) is not None:
            continue
        touching = {chain_of[q] for q in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)) if q in chain_of}
        if len(touching) < 2:
            continue
        b = board.copy()
        try:
            b.play(r, c, opp)
        except ValueError:
            continue
        if b.get(r, c) != opp:
            continue
        libs = next(len(lb) for cc, grp, lb in chains(b, size) if (r, c) in grp)
        if libs >= 2:
            out.append(_gtp(r, c))
    return out


def _mine(own: list[float], stones: list[str], size: int, color: str) -> float:
    s = 1 if color == "B" else -1
    return s * sum(own[gtp_to_idx(v, size)] for v in stones) / len(stones)


def _dist(v: str, stones: list[str]) -> int:
    a = gtp_to_rc(v)
    if a is None:
        return 99
    return min(max(abs(a[0] - b[0]), abs(a[1] - b[1])) for b in map(gtp_to_rc, stones))


def same_group(a: list[str], b: list[str]) -> bool:
    sa, sb = set(a), set(b)
    return len(sa & sb) >= 0.5 * min(len(sa), len(sb))


# ---------- 1. ownership pass ----------------------------------------------------------

def ownership_pass(engine, game: dict[str, Any], rules: str) -> dict[str, list[float]]:
    req = Position(game, [], rules).request(OWN_VISITS, includeOwnership=True)
    req["moves"] = [[m["color"], m["gtp"]] for m in game["moves"]]
    req["analyzeTurns"] = list(range(len(game["moves"]) + 1))
    if game["moves"] and game["setup"]["B"] and not game["setup"]["W"] and game["moves"][0]["color"] == "W":
        req["initialPlayer"] = "W"
    engine.submit(req)
    resps = engine.wait(req["id"], len(req["analyzeTurns"]))
    return {str(r["turnNumber"]): [round(v, 3) for v in r.get("ownership", [])] for r in resps}


# ---------- 2. screen ------------------------------------------------------------------

def screen(game: dict[str, Any], rows: list[dict[str, Any]], own: dict[str, list[float]],
           limit: int = MAX_SCREENED) -> list[dict[str, Any]]:
    """Your moves after which one of your groups looks unsafe. Cheap: board checks + the ownership pass."""
    size, me = game["board_size"], game["me"]["color"]
    by_move = {r["move_number"]: r for r in rows if r["is_me"]}
    boards = [b.copy() for b, _ in replay(size, game["setup"], game["moves"])]
    out = []
    for m, r in sorted(by_move.items()):
        ob, oa = own.get(str(m - 1)), own.get(str(m))
        if not ob or not oa or r["move"] == "pass":
            continue
        board = boards[m]
        for g in groups(board, size, me):
            if len(g["stones"]) < MIN_STONES:
                continue
            old = [v for v in g["stones"] if v != r["move"]]
            if not old:
                continue
            before, after = _mine(ob, old, size, me), _mine(oa, g["stones"], size, me)
            if before < -0.3:          # already lost before this move
                continue
            cuts = open_cuts(board, size, me, g["rc"])
            drop = before - after
            flags = []
            if drop >= 0.25:
                flags.append("ownership_drop")
            if cuts:
                flags.append("open_cut")
            if g["min_chain_libs"] <= 2:
                flags.append("few_liberties")
            if not flags or after > 0.85:
                continue
            near = _dist(r["move"], g["stones"]) <= 2
            score = len(g["stones"]) * (max(0.0, 0.9 - after) + 0.6 * ("ownership_drop" in flags)
                                        + 0.3 * bool(cuts) + 0.3 * ("few_liberties" in flags))
            out.append({"move_number": m, "move": r["move"], "stones": g["stones"], "flags": flags,
                        "cutting_points": cuts, "liberties": g["liberties"],
                        "kind": "weakened" if near else "elsewhere",
                        "owner_before": round(before, 2), "owner_after": round(after, 2), "score": round(score, 2)})
    # at most 2 moves per group, then the best `limit`
    out.sort(key=lambda c: -c["score"])
    kept, per_group = [], []
    for c in out:
        k = next((i for i, (st, _) in enumerate(per_group) if same_group(st, c["stones"])), None)
        if k is None:
            per_group.append((c["stones"], 1))
        elif per_group[k][1] >= 2:
            continue
        else:
            per_group[k] = (per_group[k][0], per_group[k][1] + 1)
        kept.append(c)
        if len({x["move_number"] for x in kept}) >= limit:
            break
    return kept


def safe_move(row: dict[str, Any], pos: dict[str, Any], stones: list[str], color: str) -> str:
    """KataGo's best move, or, when that is far from the group, KataGo's nearest candidate to it that is almost as good."""
    best = row["best_move"]
    if best and _dist(best, stones) <= 2:
        return best
    s = 1 if color == "B" else -1
    tops = pos.get("top_moves", [])
    if not tops:
        return best
    top_lead = s * tops[0]["score_lead_b"]
    near = [t for t in tops if t["move"] != "pass" and _dist(t["move"], stones) <= 2
            and top_lead - s * t["score_lead_b"] <= FIX_SLACK]
    return min(near, key=lambda t: _dist(t["move"], stones))["move"] if near else best


def _candidate_near(pos: dict[str, Any], stones: list[str], color: str, best: str | None) -> str | None:
    """KataGo's best move if it is next to `stones`, else its nearest candidate to them within FIX_SLACK points."""
    if best and best != "pass" and _dist(best, stones) <= 2:
        return best
    s = 1 if color == "B" else -1
    tops = pos.get("top_moves", [])
    if not tops:
        return None
    top_lead = s * tops[0]["score_lead_b"]
    near = [t for t in tops if t["move"] != "pass" and _dist(t["move"], stones) <= 2
            and top_lead - s * t["score_lead_b"] <= FIX_SLACK]
    return min(near, key=lambda t: _dist(t["move"], stones))["move"] if near else None


def screen_attacks(game: dict[str, Any], rows: list[dict[str, Any]], own: dict[str, list[float]],
                   analysis_pos: dict[int, dict[str, Any]], limit: int = MAX_ATTACKS) -> list[dict[str, Any]]:
    """Your moves played away from a weak enemy group when a good attacking move next to it was there."""
    size, me = game["board_size"], game["me"]["color"]
    opp = "W" if me == "B" else "B"
    boards = [b.copy() for b, _ in replay(size, game["setup"], game["moves"])]
    out = []
    for r in rows:
        if not r["is_me"] or r["move"] == "pass":
            continue
        m = r["move_number"]
        ob = own.get(str(m - 1))
        if not ob:
            continue
        board = boards[m - 1]
        for g in groups(board, size, opp):
            if len(g["stones"]) < MIN_STONES or _dist(r["move"], g["stones"]) <= 2:
                continue
            o = _mine(ob, g["stones"], size, opp)
            if o < -0.3 or o > 0.85:        # already dead, or clearly alive
                continue
            cuts = open_cuts(board, size, opp, g["rc"])
            flags = (["unsettled"] if o < 0.6 else []) + (["open_cut"] if cuts else []) + \
                    (["few_liberties"] if g["min_chain_libs"] <= 2 else [])
            if not flags:
                continue
            alt = _candidate_near(analysis_pos.get(m - 1, {}), g["stones"], me, r["best_move"])
            if not alt:
                continue
            score = len(g["stones"]) * (max(0.0, 0.9 - o) + 0.3 * bool(cuts) + 0.3 * ("few_liberties" in flags))
            out.append({"move_number": m, "move": r["move"], "stones": g["stones"], "owner": opp, "flags": flags,
                        "cutting_points": cuts, "liberties": g["liberties"], "kind": "missed_attack",
                        "safe_move": alt, "owner_before": round(o, 2), "score": round(score, 2)})
    return _keep(out, limit)


def screen_overcautious(game: dict[str, Any], rows: list[dict[str, Any]], own: dict[str, list[float]],
                        limit: int = MAX_CAUTIOUS) -> list[dict[str, Any]]:
    """Your moves right next to your own group that already looked safe, when the best move was elsewhere and the
    defence lost points."""
    size, me = game["board_size"], game["me"]["color"]
    boards = [b.copy() for b, _ in replay(size, game["setup"], game["moves"])]
    out = []
    for r in rows:
        if not r["is_me"] or r["move"] == "pass" or r["point_loss"] < CAUTIOUS_LOSS or not r["best_move"]:
            continue
        m = r["move_number"]
        ob = own.get(str(m - 1))
        rc = gtp_to_rc(r["move"])
        opp_c = "w" if me == "B" else "b"
        touches = any(0 <= y < size and 0 <= x < size and boards[m - 1].get(y, x) == opp_c
                      for y, x in ((rc[0] + 1, rc[1]), (rc[0] - 1, rc[1]), (rc[0], rc[1] + 1), (rc[0], rc[1] - 1)))
        if not ob or touches:      # a contact move is a fight, not a quiet defence
            continue
        for g in groups(boards[m], size, me):
            if r["move"] not in g["stones"] and _dist(r["move"], g["stones"]) > 1:
                continue
            old = [v for v in g["stones"] if v != r["move"]]
            if len(old) < MIN_STONES or _dist(r["best_move"], g["stones"]) <= 2:
                continue
            o = _mine(ob, old, size, me)
            if o < 0.7:
                continue
            out.append({"move_number": m, "move": r["move"], "stones": old, "owner": me, "flags": ["looked_safe"],
                        "cutting_points": [], "liberties": g["liberties"], "kind": "overcautious",
                        "safe_move": r["best_move"], "owner_before": round(o, 2), "score": r["point_loss"]})
            break
    return _keep(out, limit)


def _keep(out: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    out.sort(key=lambda c: -c["score"])
    kept = []
    for c in out:
        if sum(same_group(k["stones"], c["stones"]) for k in kept) >= 2 or any(k["move_number"] == c["move_number"] for k in kept):
            continue
        kept.append(c)
        if len(kept) == limit:
            break
    return kept


# ---------- 3. playouts ----------------------------------------------------------------

def _dies(ownership: list[float], stones: list[str], size: int, color: str) -> bool:
    return bool(ownership) and _mine(ownership, stones, size, color) < 0


def _area_value(start: list[float], finals: list[list[float]], stones: list[str], size: int, color: str) -> float:
    """Points that change hands around the group when it dies: stones and the area within two lines of it."""
    s = 1 if color == "B" else -1
    rcs = [gtp_to_rc(v) for v in stones]
    area = {(r + dr, c + dc) for r, c in rcs for dr in range(-2, 3) for dc in range(-2, 3)
            if 0 <= r + dr < size and 0 <= c + dc < size}
    if not finals:
        return 0.0
    tot = 0.0
    for f in finals:
        for r, c in area:
            i = (size - 1 - r) * size + c
            tot += max(0.0, s * (start[i] - f[i]))
    return tot / len(finals) + len(stones)   # captured stones count again as prisoners


def attack_point(results: list[dict[str, Any]], stones: list[str], color: str, size: int) -> str | None:
    """The opponent move that most often starts the trouble in playouts where the group dies: their first move
    touching the group or one of its liberties."""
    opp = "W" if color == "B" else "B"
    firsts = Counter()
    for res in results:
        if not _dies(res["ownership"], stones, size, color):
            continue
        for c, v in res["line"]:
            if c == opp and v != "pass" and _dist(v, stones) <= 1:
                firsts[v] += 1
                break
    return firsts.most_common(1)[0][0] if firsts else None


def decided(kind: str, dies_after_move: float, dies_after_safe: float, n: int) -> bool:
    """Whether a spot's playouts already answer its question, so it needs no more.

    The question is whether the death rates clear the bar the moment needs: for a weak group, the group must die at
    least MIN_EXTRA_DEATHS more often after your move than after the safe move (the other way round for a missed
    attack); for an overcautious move, the group must die at most CAUTIOUS_SAFE after the move elsewhere. A spot is
    decided once its rate sits more than Z standard errors from that bar, or at MAX_PLAYOUTS, or (weak groups and
    attacks) when nothing died either way in the first round. The standard error uses
    (deaths + 0.5) / (n + 1), so a spot where nothing ever dies isn't taken as certain after a handful of playouts.
    """
    if n >= MAX_PLAYOUTS:
        return True
    if dies_after_move == 0 and dies_after_safe == 0 and kind != "overcautious":
        return True   # nothing died either way in a whole round: no weak group or attack to show

    sm = lambda p: (p * n + 0.5) / (n + 1)  # noqa: E731
    var = lambda p: sm(p) * (1 - sm(p)) / n  # noqa: E731
    if kind == "overcautious":
        stat, bar, se = dies_after_safe, CAUTIOUS_SAFE, var(dies_after_safe) ** 0.5
    else:
        stat = dies_after_safe - dies_after_move if kind == "missed_attack" else dies_after_move - dies_after_safe
        bar, se = MIN_EXTRA_DEATHS, (var(dies_after_move) + var(dies_after_safe)) ** 0.5
    return abs(stat - bar) > Z * se


def run_safety_game(engine, game: dict[str, Any], rows: list[dict[str, Any]], analysis: dict[str, Any],
                    rules_default: str, log=print, playout_engine=None) -> dict[str, Any]:
    """playout_engine, if given, runs the human-style playout moves (the human model loaded as its main model, so each
    move costs one network evaluation instead of two); engine does everything else."""
    size, me = game["board_size"], game["me"]["color"]
    opp = "W" if me == "B" else "B"
    rules = (game.get("rules") or "").lower()
    rules = rules if rules in KATAGO_RULES else rules_default
    rank = human_profile(game["me"]["rank"]) or "rank_20k"
    t0 = time.time()
    # the first pass's ownership (100 visits) when it has it; older analyses without it get a pass of their own
    own = ({str(p["turn"]): p["ownership"] for p in analysis["positions"]}
           if all(p.get("ownership") for p in analysis["positions"]) else ownership_pass(engine, game, rules))
    pos = {p["turn"]: p for p in analysis["positions"]}
    by_move = {r["move_number"]: r for r in rows}
    cands = screen(game, rows, own)
    for c in cands:
        c["owner"] = me
        c["safe_move"] = safe_move(by_move[c["move_number"]], pos.get(c["move_number"] - 1, {}), c["stones"], me)
    cands += screen_attacks(game, rows, own, pos) + screen_overcautious(game, rows, own)
    cands = [c for c in cands if c["safe_move"] not in (None, c["move"])]
    log(f"    screen: {len(cands)} spots at {len({c['move_number'] for c in cands})} moves ({time.time() - t0:.0f}s)")
    moves = [[m["color"], m["gtp"]] for m in game["moves"]]

    # playouts: after your move, and after the better move, for each candidate, in rounds of ROUND a side; a spot
    # leaves once its answer is clear (decided), so clear spots cost one round and only close calls go to the cap
    runs: dict[int, tuple[list, list]] = {id(c): ([], []) for c in cands}

    def rates(c):
        pr, sr = runs[id(c)]
        f = lambda rs: sum(_dies(r["ownership"], c["stones"], size, c["owner"]) for r in rs) / len(rs)  # noqa: E731
        return f(pr), f(sr)

    live, seed, total = list(cands), 7, 0
    while live:
        starts = []
        for c in live:
            m = c["move_number"]
            starts += [Position(game, moves[:m], rules)] * ROUND
            starts += [Position(game, moves[:m - 1] + [[me, c["safe_move"]]], rules)] * ROUND
        res = play_out(playout_engine or engine, starts, rank, DEPTH, seed=seed, eval_visits=EVAL_VISITS,
                       eval_engine=engine)
        total += len(starts)
        seed += 1
        for j, c in enumerate(live):
            k = j * 2 * ROUND
            runs[id(c)][0].extend(res[k:k + ROUND])
            runs[id(c)][1].extend(res[k + ROUND:k + 2 * ROUND])
        live = [c for c in live if not decided(c["kind"], *rates(c), len(runs[id(c)][0]))]
    log(f"    playouts: {total} at {rank}, {sum(len(r[0]) > ROUND for r in runs.values())} spots needed more than "
        f"{ROUND} a side ({time.time() - t0:.0f}s)")
    scored = []
    for c in cands:
        played_res, safe_res = runs[id(c)]
        owner = c["owner"]
        dp, ds = rates(c)
        c["playouts"] = len(played_res)
        if c["kind"] == "missed_attack":     # the enemy group dies more often after the attack
            dying = [r["ownership"] for r in safe_res if _dies(r["ownership"], c["stones"], size, owner)]
            extra = ds - dp
        else:
            dying = [r["ownership"] for r in played_res if _dies(r["ownership"], c["stones"], size, owner)]
            extra = dp - ds
        value = _area_value(own[str(c["move_number"] - 1)], dying, c["stones"], size, owner) if dying else 2.0 * len(c["stones"])
        c.update({"dies_after_move": dp, "dies_after_safe": ds, "value": round(value, 1),
                  "risk": round(max(0.0, extra) * value, 1),
                  "attack": attack_point(played_res, c["stones"], me, size) if owner == me else None,
                  "point_loss": by_move[c["move_number"]]["point_loss"]})
        if c["kind"] == "overcautious":       # cost is the points the defence gave away, if the group was safe anyway
            c["risk"] = c["point_loss"] if ds <= CAUTIOUS_SAFE and ds - dp <= 0.1 else 0.0
        scored.append(c)

    # one moment per group and per move: top weak groups, plus the best missed attack and overcautious move
    best: list[dict[str, Any]] = []

    def take(pool, n, need_extra):
        got = 0
        for c in sorted(pool, key=lambda c: -c["risk"]):
            if got == n:
                break
            if c["risk"] < MIN_RISK or (need_extra and abs(c["dies_after_move"] - c["dies_after_safe"]) < MIN_EXTRA_DEATHS):
                continue
            if any(same_group(b["stones"], c["stones"]) or b["move_number"] == c["move_number"] for b in best):
                continue
            best.append(c)
            got += 1

    take([c for c in scored if c["kind"] in ("weakened", "elsewhere")], TOP, True)
    take([c for c in scored if c["kind"] == "missed_attack"], TOP_EXTRA, True)
    take([c for c in scored if c["kind"] == "overcautious"], TOP_EXTRA, False)

    # lines to draw: the better move and how it goes on; for your own weak groups also the attack
    reqs = []
    for c in best:
        m = c["move_number"]
        reqs.append(Position(game, moves[:m - 1] + [[me, c["safe_move"]]], rules).request(LINE_VISITS))
        if c["attack"]:
            reqs.append(Position(game, moves[:m] + [[opp, c["attack"]]], rules)
                        .request(LINE_VISITS, includeOwnership=True))
    resps = iter(ask(engine, reqs))
    for c in best:
        r = next(resps)
        pv = sorted(r.get("moveInfos", []), key=lambda x: x.get("order", 99))
        c["safe_line"] = [c["safe_move"]] + (pv[0]["pv"][:7] if pv else [])
        if c["attack"]:
            r = next(resps)
            pv = sorted(r.get("moveInfos", []), key=lambda x: x.get("order", 99))
            c["attack_line"] = [c["attack"]] + (pv[0]["pv"][:7] if pv else [])
            c["dies_even_with_best_defence"] = _dies(r.get("ownership", []), c["stones"], size, me)
        else:
            c["attack_line"], c["dies_even_with_best_defence"] = [], False
    log(f"    {len(best)} group-safety moments ({time.time() - t0:.0f}s)")
    return {"schema_version": SAFETY_SCHEMA_VERSION, "game_id": game["game_id"], "rank_profile": rank,
            "settings": {"round": ROUND, "max_playouts": MAX_PLAYOUTS, "z": Z, "depth": DEPTH,
                         "eval_visits": EVAL_VISITS},
            "screened": scored, "moments": best}


def run_safety(cfg, root: Path, games: list[dict[str, Any]], force: bool = False, log=print) -> None:
    from .katago import Engine
    from .cli import write_json

    data = root / cfg["paths"]["data_dir"]
    out = data / "safety"
    def stale(g):
        f = out / f"{g['game_id']}.json"
        return not f.exists() or json.loads(f.read_text()).get("schema_version") != SAFETY_SCHEMA_VERSION
    todo = [g for g in games if force or stale(g)]
    todo = [g for g in todo if (data / "analysis" / f"{g['game_id']}.json").exists()]
    if not todo:
        return
    k = cfg["katago"]
    human = root / k["human_model"] if k.get("human_model") else None
    if not human or not human.exists():
        log("Group safety needs the human-style model (katago.human_model); skipped")
        return
    rows_all: dict[str, list[dict[str, Any]]] = {}
    for line in (data / "derived" / "moves.jsonl").open():
        r = json.loads(line)
        rows_all.setdefault(r["game_id"], []).append(r)
    log(f"Group safety for {len(todo)} game(s)")
    # one engine for searches and scoring, one with the human model as its main model for the playout moves; the
    # games run side by side (e.g. both players of a shared game) so their requests share the GPU's batches
    engine = Engine(k["binary"], Path(k["config"]), Path(k["model"]), k["visits"], threads=128, search_threads=1)
    playout_engine = Engine(k["binary"], Path(k["config"]), human, 1, threads=128, search_threads=1)

    def one(g):
        lines = []
        analysis = json.loads((data / "analysis" / f"{g['game_id']}.json").read_text())
        res = run_safety_game(engine, g, rows_all.get(g["game_id"], []), analysis, k["rules"], lines.append,
                              playout_engine)
        write_json(out / f"{g['game_id']}.json", res)
        return lines

    try:
        with ThreadPoolExecutor(max_workers=max(1, len(todo))) as pool:
            for g, lines in zip(todo, pool.map(one, todo)):
                log(f"  {g['source']['filename']} ({g['me']['color']})")
                for line in lines:
                    log(line)
    finally:
        engine.close()
        playout_engine.close()


def load_safety(data: Path, game_id: str) -> dict[str, Any] | None:
    p = data / "safety" / f"{game_id}.json"
    return json.loads(p.read_text()) if p.exists() else None
