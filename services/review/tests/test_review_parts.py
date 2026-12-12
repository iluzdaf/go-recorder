import json

from goreport.review_parts import PARTS_SCHEMA_VERSION, build, export, part_path


def _game():
    return {"game_id": "g-b", "board_size": 9, "komi": 6.5, "handicap": 0, "result": "W+3.5",
            "source": {"filename": "g.sgf"},
            "players": {"B": {"name": "Ann", "rank": None}, "W": {"name": "Bob", "rank": "5k"}},
            "me": {"color": "B", "name": "Ann", "rank": "12k", "rank_source": "estimated",
                   "rank_label": "about 14k to 11k"}}


def _rows():
    moves = [("B", "E5", 0.0, 0.50, 0.50), ("W", "C3", 0.5, 0.50, 0.52), ("B", "G7", 6.0, 0.48, 0.30),
             ("W", "D4", 0.0, 0.70, 0.70)]
    rows = []
    for i, (c, mv, loss, before, after) in enumerate(moves, 1):
        rows.append({"game_id": "g-b", "move_number": i, "color": c, "move": mv, "player": "Ann" if c == "B" else "Bob",
                     "is_me": c == "B", "point_loss": loss, "is_best": loss == 0, "best_human_prob": 0.4,
                     "winrate_before": before, "winrate_after": after, "winrate_loss": max(0.0, before - after),
                     "phase": "opening", "best_move": mv if loss == 0 else "D5", "lead_after": 0.0})
    return rows


def _data(tmp_path):
    d = tmp_path / "data"
    (d / "analysis").mkdir(parents=True)
    (d / "derived").mkdir()
    positions = [{"turn": t, "top_moves": [{"move": "D5", "pv": ["D5", "C4"], "score_lead_b": 1.0}]} for t in range(5)]
    (d / "analysis" / "g-b.json").write_text(json.dumps({"positions": positions,
                                                          "engine": {"max_visits": 100, "human_profile": "rank_12k"}}))
    (d / "derived" / "moves.jsonl").write_text("".join(json.dumps(r) + "\n" for r in _rows()))
    return d


def test_overview_is_ready_after_derive_and_carries_both_sides(tmp_path):
    parts = build({}, _data(tmp_path), _game())
    assert list(parts) == ["overview"]          # no deep pass yet: only the overview
    o = parts["overview"]
    assert o["won"] is False and o["players"]["B"]["rank_label"] == "about 14k to 11k"
    assert o["players"]["W"] == {"name": "Bob", "rank": "5k", "rank_source": "sgf"}
    assert [m["label"] for m in o["moves"]] == ["best", "best", "mistake", "best"]
    assert o["moves"][2]["best_line"] == ["D5", "C4"]
    assert o["sides"]["B"]["labels"]["mistake"] == 1 and o["sides"]["W"]["labels"]["best"] == 2
    assert o["win_chance"][0] == {"turn": 0, "you": 0.5} and len(o["win_chance"]) == 5


def test_export_writes_a_part_only_when_it_changed(tmp_path):
    d = _data(tmp_path)
    written = []
    def write_json(p, obj):
        written.append(p.name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj))
    assert export({}, d, _game(), write_json) == ["overview"]
    doc = json.loads(part_path(d, "g-b", "overview").read_text())
    assert doc["schema_version"] == PARTS_SCHEMA_VERSION and doc["part"] == "overview" and doc["game_id"] == "g-b"
    assert export({}, d, _game(), write_json) == []
    assert written == ["overview.json"]
