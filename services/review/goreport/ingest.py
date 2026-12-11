"""Read SGF kifus into normalised game records (schema: docs/schema.md, `game`)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sgfmill import sgf

from .board import position_hashes

GAME_SCHEMA_VERSION = 1
COLS = "ABCDEFGHJKLMNOPQRST"
MIN_MOVES_SHARED = 30   # shared games shorter than this are not reviewed


def to_gtp(rc: tuple[int, int] | None, size: int) -> str:
    """sgfmill (row, col) with row 0 at the bottom -> GTP vertex like 'D4'."""
    if rc is None:
        return "pass"
    row, col = rc
    return f"{COLS[col]}{row + 1}"


def to_sgf(rc: tuple[int, int] | None, size: int) -> str:
    if rc is None:
        return ""
    row, col = rc
    return chr(ord("a") + col) + chr(ord("a") + (size - 1 - row))


def parse_rank(value: str | None) -> str | None:
    if not value:
        return None
    m = re.match(r"^\s*(\d+)\s*([kdp])", value.strip().lower())
    return f"{m.group(1)}{m.group(2)}" if m else None


def rank_to_number(rank: str | None) -> float | None:
    """Kyu/dan as one number: 30k -> -29, 1k -> 0, 1d -> 1, 5d -> 5."""
    r = parse_rank(rank)
    if not r:
        return None
    n, kind = int(r[:-1]), r[-1]
    return float(1 - n) if kind == "k" else float(n)


def _date_from(root_date: str | None, filename: str) -> str | None:
    for text in (root_date or "", filename):
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
        if m:
            return "-".join(m.groups())
        m = re.match(r"\((\d{2})(\d{2})(\d{2})\)", text)  # Agora: (YYMMDD)
        if m:
            return f"20{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


def _source_app(root) -> str | None:
    if root.has_property("AP"):
        ap = root.get_raw("AP").decode("utf-8", "replace")
        return ap.split(":")[0]
    if root.has_property("PC") and "online-go" in root.get("PC"):
        return "OGS"
    return None


@dataclass
class PlayerMatch:
    color: str | None
    name: str | None


def find_me(players: dict[str, dict[str, Any]], aliases: list[str]) -> PlayerMatch:
    wanted = {a.strip().lower() for a in aliases}
    hits = [c for c in ("B", "W") if (players[c]["name"] or "").strip().lower() in wanted]
    if len(hits) == 1:
        return PlayerMatch(hits[0], players[hits[0]]["name"])
    return PlayerMatch(None, None)


def load_game(path: Path, aliases: list[str], default_rank: str | None) -> dict[str, Any]:
    raw = path.read_bytes()
    game = sgf.Sgf_game.from_bytes(raw)
    root = game.get_root()
    size = game.get_size()

    def prop(name: str) -> str | None:
        try:
            return root.get(name) if root.has_property(name) else None
        except ValueError:
            return root.get_raw(name).decode("utf-8", "replace")

    players = {
        "B": {"name": prop("PB") or None, "rank": parse_rank(prop("BR"))},
        "W": {"name": prop("PW") or None, "rank": parse_rank(prop("WR"))},
    }
    me = find_me(players, aliases)

    ab, aw, _ = root.get_setup_stones()
    setup = {
        "B": sorted(to_gtp(p, size) for p in ab),
        "W": sorted(to_gtp(p, size) for p in aw),
    }

    moves: list[dict[str, Any]] = []
    comments: list[dict[str, Any]] = []
    if root.has_property("C"):
        comments.append({"move_number": 0, "text": root.get("C")})
    seq = game.get_main_sequence()
    for node in seq[1:]:
        color, point = node.get_move()
        if color is None:
            continue
        mn = len(moves) + 1
        moves.append({
            "move_number": mn,
            "color": color.upper(),
            "gtp": to_gtp(point, size),
            "sgf": to_sgf(point, size),
        })
        if node.has_property("C"):
            text = node.get("C").strip()
            if text and not re.fullmatch(r"\d{1,3}", text):  # skip bare move counters
                comments.append({"move_number": mn, "text": text})

    # Position keys for every position 0..N (position k = after k moves), for joining
    # with commentary / other sources. See board.position_hashes.
    hashes = position_hashes(size, setup, moves)
    for i, m in enumerate(moves):
        m["position_before"] = hashes[i]

    komi = root.get("KM") if root.has_property("KM") else None
    try:
        handicap = int(prop("HA") or 0)
    except (TypeError, ValueError):
        handicap = 0
    if komi is None:
        komi = 0.5 if handicap > 1 else 6.5

    my_rank = players[me.color]["rank"] if me.color else None
    main_line = "".join(m["color"] + m["sgf"] for m in moves)
    game_id = hashlib.sha1(
        f"{size}|{setup}|{main_line}".encode()
    ).hexdigest()[:12]

    return {
        "schema_version": GAME_SCHEMA_VERSION,
        "game_id": game_id,
        "source": {
            "filename": path.name,
            "path": str(path),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "app": _source_app(root),
            "url": prop("PC") if prop("PC") and "http" in prop("PC") else None,
        },
        "date": _date_from(prop("DT"), path.name),
        "board_size": size,
        "komi": float(komi),
        "handicap": handicap,
        "rules": (prop("RU") or None),
        "result": prop("RE") or None,
        "players": players,
        "me": {
            "color": me.color,
            "name": me.name,
            "rank": my_rank or (default_rank if me.color else None),
            "rank_source": "sgf" if my_rank else ("default" if me.color else None),
        },
        "setup": setup,
        "moves": moves,
        "final_position": hashes[-1],
        "comments": comments,
    }


def load_side(path: Path, color: str) -> dict[str, Any]:
    """The game reviewed from one player's side, for shared games where nobody is "me".

    The record's game_id gets the side as a suffix ("<id>-b"), so both sides' reviews can sit side by side; the
    shared game itself stays under base_game_id. The rank comes from the SGF; when it is missing it stays None
    for strength.estimate to fill in.
    """
    g = load_game(path, [], None)
    p = g["players"][color]
    g["base_game_id"] = g["game_id"]
    g["game_id"] = f"{g['game_id']}-{color.lower()}"
    g["me"] = {"color": color, "name": p["name"], "rank": p["rank"], "rank_source": "sgf" if p["rank"] else None}
    return g
