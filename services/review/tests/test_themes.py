import json

from goreport.themes import LLM_CHOICES, THEMES, pick_themes, theme_for


def test_detectors_and_proverb_win_over_signals():
    p = {"signals": ["atari_ignored"], "best_signals": []}
    assert theme_for({}, p, detector="groups") == ("groups", "detector")
    assert theme_for({}, p, detector="sente") == ("sente", "detector")
    assert theme_for({}, p, csc_flagged=True) == ("direction", "proverb")


def test_signals_follow_the_report_card_reasons():
    assert theme_for({}, {"signals": ["own_group_unsettled", "smaller_area"], "best_signals": ["best:cut"]}) == ("groups", "signals")
    assert theme_for({}, {"signals": ["smaller_area"], "best_signals": ["best:connection"]}) == ("cutting", "signals")
    assert theme_for({}, {"signals": [], "best_signals": ["best:capture"]}) == ("captures", "signals")
    assert theme_for({}, {"signals": ["smaller_area"], "best_signals": []}) == ("direction", "signals")


def test_nothing_fired_means_fights_with_no_source():
    assert theme_for({}, {"signals": ["hane", "extension", "cut"], "best_signals": []}) == ("fights", "none")
    assert theme_for({}, None) == ("fights", "none")
    assert set(LLM_CHOICES) - {"unclear"} <= set(THEMES) and "sente" not in LLM_CHOICES


def test_pick_themes_caches_by_note_and_rejects_unknown_themes(tmp_path):
    items = [{"move_number": 12, "phase": "opening", "lesson": "a", "text": "the shape was heavy here"},
             {"move_number": 40, "phase": "middlegame", "lesson": "b", "text": "note b about it"}]
    calls = []

    def runner(prompt):
        calls.append(prompt)
        return {"themes": [{"move_number": 12, "theme": "shape", "evidence": "The shape was heavy"},
                           {"move_number": 40, "theme": "made_up", "evidence": "note b about"}]}

    path = tmp_path / "t.json"
    assert pick_themes(items, path, runner, log=lambda *a: None) == {12: "shape"}
    assert len(calls) == 1 and "Move 40" in calls[0]
    saved = json.loads(path.read_text())["12"]
    assert saved["theme"] == "shape" and saved["evidence"] == "The shape was heavy"
    # second time: 12 comes from the cache, only 40 is asked again; with no runner nothing is asked
    assert pick_themes(items, path, None) == {12: "shape"}
    pick_themes(items, path, runner, log=lambda *a: None)
    assert len(calls) == 2 and "Move 12" not in calls[1]
    # a changed note is asked again
    items[0]["text"] = "rewritten"
    pick_themes(items, path, runner, log=lambda *a: None)
    assert "Move 12" in calls[2]


def test_pick_themes_turns_unquoted_picks_to_unclear(tmp_path):
    items = [{"move_number": 1, "phase": "endgame", "lesson": "", "text": "you lost the corner territory"},
             {"move_number": 2, "phase": "endgame", "lesson": "", "text": "a quiet move"},
             {"move_number": 3, "phase": "endgame", "lesson": "", "text": "the cut split your stones"}]

    def runner(prompt):
        return {"themes": [{"move_number": 1, "theme": "endgame", "evidence": "Move 1 (endgame)"},
                           {"move_number": 2, "theme": "shape", "evidence": "quiet"},
                           {"move_number": 3, "theme": "cutting", "evidence": "the cut split"}]}
    path = tmp_path / "t.json"
    assert pick_themes(items, path, runner, log=lambda *a: None) == {1: "unclear", 2: "unclear", 3: "cutting"}
    saved = json.loads(path.read_text())
    assert saved["1"]["rejected"] == "endgame" and saved["2"]["rejected"] == "shape" and "rejected" not in saved["3"]
    assert saved["3"]["evidence"] == "the cut split"


def test_pick_themes_survives_a_failing_runner(tmp_path):
    def boom(prompt):
        raise RuntimeError("no login")
    items = [{"move_number": 5, "phase": "opening", "lesson": "a", "text": "t"}]
    assert pick_themes(items, tmp_path / "t.json", boom, log=lambda *a: None) == {}


def test_fact_items_carry_only_the_checked_facts():
    from goreport.themes import fact_item, note_item, prompt_for
    row = {"move_number": 30, "phase": "middlegame"}
    f = fact_item(row, {"your_move": "C3", "best_move": "D4", "board": "x", "game_id": "g", "human_at_your_level": {}, "findings_your_move": []})
    assert f["lesson"] == "" and '"best_move": "D4"' in f["text"] and "human_at_your_level" not in f["text"] and "findings_your_move" not in f["text"]
    n = note_item(row, {"lesson": "Look first", "text": "note"})
    p = prompt_for([f, n])
    assert "Move 30 (middlegame).\nChecked facts" in p and "Lesson: Look first" in p


def test_report_card_uses_picks_only_for_other():
    from goreport.report_why import costly_moves
    rows = [{"game_id": "g", "move_number": m, "is_me": True, "point_loss": 3.0} for m in (1, 2, 3)]
    pats = [{"game_id": "g", "move_number": 1, "signals": ["smaller_area"], "best_signals": []},
            {"game_id": "g", "move_number": 2, "signals": ["hane"], "best_signals": []},
            {"game_id": "g", "move_number": 3, "signals": [], "best_signals": []}]
    picks = {("g", 1): "shape", ("g", 2): "fights"}
    costly = costly_moves(rows, pats, lambda rs: rs, picks)
    got = {m["move_number"]: (m["reason"], m["likely"]) for m in costly}
    assert got == {1: ("small", False), 2: ("reading", True), 3: ("other", False)}   # a checked reason is never replaced
    from goreport.report_why import build_why_section
    assert {m["move_number"]: (m["miss"], m["how"]) for m in costly} == {
        1: ("bigger", "small"), 2: ("unclear", "unclear"), 3: ("unclear", "unclear")}
    html = build_why_section(costly)
    assert "What you missed" in html and "How your move fell short" in html and "Unclear" in html


def test_unclear_is_an_answer_but_never_a_theme(tmp_path):
    from goreport.themes import UNCLEAR, load_picks
    assert UNCLEAR in LLM_CHOICES and UNCLEAR not in THEMES
    d = tmp_path / "derived" / "game_themes"
    d.mkdir(parents=True)
    (d / "g.json").write_text(json.dumps({"7": {"theme": "unclear", "hash": "x"}, "9": {"theme": "shape", "hash": "y"}}))
    assert load_picks(tmp_path) == {("g", 9): "shape"}


def test_two_tables_cover_the_same_points():
    from goreport.report_why import LIKELY_SUB, _shares, build_why_section, costly_moves, miss_subs
    rows = [{"game_id": "g", "move_number": m, "is_me": True, "point_loss": float(m + 1)} for m in (1, 2, 3, 4, 5)]
    pats = [{"game_id": "g", "move_number": 1, "signals": ["smaller_area"], "best_signals": ["best:cut"]},
            {"game_id": "g", "move_number": 2, "signals": ["smaller_area"], "best_signals": ["best:connection", "best:cut"]},
            {"game_id": "g", "move_number": 3, "signals": [], "best_signals": ["best:connection"]},
            {"game_id": "g", "move_number": 4, "signals": ["hane"], "best_signals": []},
            {"game_id": "g", "move_number": 5, "signals": ["smaller_area"], "best_signals": []}]
    costly = costly_moves(rows, pats, lambda rs: rs, {("g", 4): "cutting"}, {("g", 2), ("g", 5)})
    assert [(m["miss"], m["miss_sub"], m["how"]) for m in costly] == [
        ("cut", "a cut", "small"), ("cut", "a cut", "wait"),          # small and could wait counts as could wait
        ("cut", "a connection", "spot"), ("cut", LIKELY_SUB, "spot"), ("bigger", "", "wait")]
    assert miss_subs(costly, "cut") == [("a cut", 5.0), ("a connection", 4.0), (LIKELY_SUB, 5.0)]
    assert miss_subs(costly, "bigger") == []
    tot = sum(m["point_loss"] for m in costly)
    assert sum(v for _, v in _shares(costly, "miss", ())) == sum(v for _, v in _shares(costly, "how", ())) == tot
    html = build_why_section(costly)
    assert "Answered a move that could wait" in html and "Moves" not in html and "Sente and gote" not in html


def test_reach_orders_within_reach_first():
    from goreport.report_why import reach_of
    rows = [{"rank_relative": "beyond_rank"}, {"rank_relative": None}, {"rank_relative": "missed_findable"}, {}]
    assert [reach_of(r) for r in rows] == [(2, "hard to see at your level"), (1, ""), (0, "within reach"), (1, "")]


def test_skipped_corner_is_a_sub_row_of_too_small():
    from goreport.report_why import CORNER_SUB, build_why_section, costly_moves
    rows = [{"game_id": "g", "move_number": m, "is_me": True, "point_loss": 4.0} for m in (1, 2, 3)]
    pats = [{"game_id": "g", "move_number": m, "signals": s, "best_signals": []}
            for m, s in ((1, []), (2, ["smaller_area"]), (3, []))]
    costly = costly_moves(rows, pats, lambda rs: rs, {}, {("g", 3)}, {("g", 1), ("g", 3)})
    assert [(m["how"], m["how_sub"]) for m in costly] == [("small", CORNER_SUB), ("small", ""), ("wait", "")]
    html = build_why_section(costly)
    assert CORNER_SUB in html and "other small moves" in html
    assert CORNER_SUB not in build_why_section(costly_moves(rows, pats, lambda rs: rs, {}, {("g", 3)}))
