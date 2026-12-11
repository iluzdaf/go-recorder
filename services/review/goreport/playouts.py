"""Human-style playouts: how a game goes on when two players of a given rank play it out.

Moved here from the one-off review script (reviews/<review>/kg.py). Each playout samples moves from KataGo's
human-style policy at that rank (one network evaluation per move, no search), then the final position is scored by
a short normal KataGo search with ownership. Many playouts run side by side so KataGo can batch them on the GPU.

Used by safety.py to ask "how often does this group die when 20 kyu players play on from here?".
"""

from __future__ import annotations

import itertools
import random
from typing import Any, Sequence

from .katago import Engine

COLS = "ABCDEFGHJKLMNOPQRST"
_ids = itertools.count()


def idx_to_gtp(i: int, size: int) -> str:
    if i == size * size:
        return "pass"
    y, x = divmod(i, size)
    return f"{COLS[x]}{size - y}"


def gtp_to_idx(v: str, size: int) -> int:
    if v.lower() == "pass":
        return size * size
    return (size - int(v[1:])) * size + COLS.index(v[0].upper())


def other(c: str) -> str:
    return "W" if c == "B" else "B"


class Position:
    """A game position as KataGo requests need it: setup stones, moves so far, rules, komi."""

    def __init__(self, game: dict[str, Any], moves: Sequence[Sequence[str]], rules: str):
        self.game = game
        self.size = game["board_size"]
        self.moves = [list(m) for m in moves]
        self.rules = rules

    def to_play(self) -> str:
        if self.moves:
            return other(self.moves[-1][0])
        g = self.game
        return "W" if g["setup"]["B"] and not g["setup"]["W"] and g["moves"] and g["moves"][0]["color"] == "W" else "B"

    def plus(self, extra: Sequence[Sequence[str]]) -> "Position":
        return Position(self.game, self.moves + [list(m) for m in extra], self.rules)

    def request(self, visits: int, **kw) -> dict[str, Any]:
        g = self.game
        req = {
            "id": f"po{next(_ids)}",
            "initialStones": [[c, v] for c in ("B", "W") for v in g["setup"][c]],
            "moves": self.moves,
            "rules": self.rules,
            "komi": g["komi"],
            "boardXSize": self.size, "boardYSize": self.size,
            "analyzeTurns": [len(self.moves)],
            "maxVisits": visits,
        }
        if not self.moves and self.to_play() == "W":
            req["initialPlayer"] = "W"
        req.update(kw)
        return req


def ask(engine: Engine, reqs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Send every request at once, then collect the answers in the same order."""
    for r in reqs:
        engine.submit(r)
    return [engine.wait(r["id"], 1)[0] for r in reqs]


def evaluate(engine: Engine, positions: list[Position], visits: int = 40) -> list[dict[str, Any]]:
    """Short normal search with ownership (Black = +1) for each position."""
    return ask(engine, [p.request(visits, includeOwnership=True) for p in positions])


def play_out(engine: Engine, starts: list[Position], rank: str, depth: int, seed: int = 7,
             eval_visits: int = 40, eval_engine: Engine | None = None) -> list[dict[str, Any]]:
    """One human-style playout per start position (repeat a start to play it out several times).

    engine picks the moves: either a normal engine with the human model added (moves from humanPolicy), or one with the
    human model as its main model (moves from policy, half the network work). eval_engine (default: engine) scores
    the final positions and must have a normal main model.
    Returns, per playout: the moves added ("line", [colour, gtp] pairs) and KataGo's ownership of the final position.
    """
    rng = random.Random(seed)
    games = [p.plus([]) for p in starts]
    done = [False] * len(games)
    for _ in range(depth):
        live = [j for j, d in enumerate(done) if not d]
        if not live:
            break
        resps = ask(engine, [games[j].request(1, includePolicy=True, overrideSettings={"humanSLProfile": rank})
                             for j in live])
        for j, r in zip(live, resps):
            pol = r.get("humanPolicy") or r.get("policy")
            size = games[j].size
            i = rng.choices(range(len(pol)), weights=[max(p, 0.0) for p in pol])[0]
            mv = [games[j].to_play(), idx_to_gtp(i, size)]
            games[j].moves.append(mv)
            if len(games[j].moves) >= 2 and games[j].moves[-2][1] == "pass" and mv[1] == "pass":
                done[j] = True
    finals = evaluate(eval_engine or engine, games, eval_visits)
    return [{"line": g.moves[len(s.moves):], "ownership": f.get("ownership", [])}
            for s, g, f in zip(starts, games, finals)]
