from pathlib import Path

from goreport.analyze import human_profile, policy_index
from goreport.board import position_hashes
from goreport.ingest import load_game, rank_to_number
from goreport.metrics import classify, phase_of, rank_relative


def test_policy_index_matches_katago_order():
    assert policy_index("A19", 19) == 0
    assert policy_index("T1", 19) == 360
    assert policy_index("pass", 19) == 361
    assert policy_index("D4", 9) == (9 - 4) * 9 + 3


def test_human_profile_clamps_to_model_range():
    assert human_profile("25k") == "rank_20k"
    assert human_profile("12k") == "rank_12k"
    assert human_profile("3d") == "rank_3d"
    assert rank_to_number("1k") == 0 and rank_to_number("2d") == 2


def test_canonical_hash_is_symmetry_invariant():
    a = position_hashes(9, {"B": [], "W": []}, [{"color": "B", "gtp": "C3"}])
    b = position_hashes(9, {"B": [], "W": []}, [{"color": "B", "gtp": "G7"}])
    assert a[1]["exact"] != b[1]["exact"]
    assert a[1]["canonical"] == b[1]["canonical"]


def test_ingest_main_line_and_capture(tmp_path: Path):
    # Black captures the white stone at A1 (sgf 'ai' on 9x9) with B A2 + B B1; a variation is ignored.
    sgf = "(;GM[1]FF[4]SZ[9]PB[Alice]PW[Bob]KM[6.5];B[ah];W[ai];B[bi](;W[ee])(;W[ff]))"
    p = tmp_path / "g.sgf"
    p.write_text(sgf)
    g = load_game(p, ["alice"], "22k")
    assert g["me"]["color"] == "B" and g["me"]["rank"] == "22k"
    assert [m["gtp"] for m in g["moves"]] == ["A2", "A1", "B1", "E5"]
    # after B1 captures, the position before W E5 equals "black A2 + B1, white to move": A1 was removed
    no_white = position_hashes(9, g["setup"], [{"color": "B", "gtp": "A2"}, {"color": "B", "gtp": "B1"}])
    assert g["moves"][3]["position_before"]["exact"] == no_white[2]["exact"]


def test_classification_and_phase():
    assert classify(0.3) == "best" and classify(4) == "inaccuracy" and classify(12) == "blunder"
    assert phase_of(30, 19, 0.1) == "opening"
    assert phase_of(120, 19, 0.6) == "endgame"
    assert phase_of(120, 19, 0.2) == "middlegame"


def test_rank_relative():
    assert rank_relative(6, 0.3, 0.01, False) == "missed_findable"
    assert rank_relative(6, 0.05, 0.4, False) == "rank_typical_error"
    assert rank_relative(6, 0.01, 0.05, False) == "beyond_rank"
    assert rank_relative(0, 0.01, 0.01, True) == "above_rank_find"


def test_patterns_atari_ignored_and_best_saves(tmp_path: Path):
    from goreport.patterns import patterns_for_game

    # 9x9: White stone at E5 surrounded on 3 sides by Black; White ignores the atari, KataGo's move (E6) would save it.
    sgf = "(;GM[1]FF[4]SZ[9]PB[Bob]PW[Alice]KM[6.5];B[dd];W[ee];B[de];W[cc];B[fe];W[gg];B[ef];W[aa])"
    p = tmp_path / "g.sgf"
    p.write_text(sgf)
    g = load_game(p, ["alice"], "22k")
    rows = {8: {"best_move": "E6"}}
    out, problem = patterns_for_game(g, rows, None)
    assert problem is None
    last = out[-1]
    assert last["move_number"] == 8 and last["is_me"]
    assert "atari_ignored" in last["signals"]
    assert "best:saves_atari" in last["best_signals"]
    assert any(f["concept"] == "atari_given" for f in out[6]["findings"])  # B E4 put E5 in atari


def test_coach_check_note_flags_unshown_coordinates():
    from goreport.coach import check_note, coords_in

    assert coords_in("play 1 at J16, not I5 or T20; H16 and J16", 19) == ["J16", "H16"]
    fact = {"size": 19, "your_move": "L7", "best_move": "J16",
            "best_line": [{"move": "J16"}, {"move": "H17"}], "punish_line": [{"move": "A16"}]}
    note = {"text": "1 at J16, then 2 at H17. L7 was small; see A16 and C3.", "best_len": 2, "punish_len": 1, "extra_marks": []}
    assert check_note(note, fact) == ["C3"]


def test_coach_writer_retries_until_checks_pass(tmp_path):
    from goreport.coach_writer import write_notes

    fact = {"game_id": "g", "move_number": 5, "size": 19, "you": "B", "your_move": "D4", "best_move": "C3",
            "best_line": [{"move": "C3", "color": "B", "captures": []}, {"move": "D3", "color": "W", "captures": []}],
            "punish_line": [{"move": "C3", "color": "W", "captures": []}], "confirmed_loss_200_visits": 5.0,
            "territory_map_flips": {"became_theirs": [], "became_yours": []}, "board": "."}
    body = " ".join(["word"] * 80)
    bad = {"lesson": "x", "text": f"1 at D3 and Q16. {body}", "best_len": 2, "punish_len": 0, "extra_marks": [], "shade": False,
           "group_stones": []}
    good = {**bad, "text": f"1 at C3, then 2 at D3, and your D4. {body}"}
    answers, prompts = iter([bad, good]), []

    def runner(p):
        prompts.append(p)
        return next(answers)

    notes = write_notes([fact], tmp_path / "notes.json", runner, "test", log=lambda *a: None)
    assert len(notes) == 1 and notes[0]["text"].startswith("1 at C3")
    assert "Q16" in prompts[1] and "1 at D3" in prompts[1]  # the failed checks are fed back
    # cached: a second run doesn't call the runner
    assert write_notes([fact], tmp_path / "notes.json", lambda p: 1 / 0, "test", log=lambda *a: None)[0]["author"] == "test"


def _row(n, me, wr_b, wr_a, loss=0.0, is_best=False, best_hp=None, phase="middlegame"):
    return {"move_number": n, "is_me": me, "winrate_before": wr_b, "winrate_after": wr_a, "point_loss": loss,
            "is_best": is_best, "best_human_prob": best_hp, "phase": phase, "winrate_loss": max(0, wr_b - wr_a)}


def test_game_report_labels_and_brilliant():
    from goreport.game_report import label_move, thresholds_for

    th = thresholds_for("22k")
    assert th == (2.0, 5.0, 10.0) and thresholds_for("5k") == (1.5, 3.0, 6.0) and thresholds_for("2d") == (1.0, 2.0, 4.0)
    assert label_move(_row(1, True, .5, .5, 1.0), th, None) == "good"
    assert label_move(_row(1, True, .5, .4, 2.0), th, None) == "inaccuracy"
    assert label_move(_row(1, True, .5, .3, 7.0), th, None) == "mistake"
    assert label_move(_row(1, True, .5, .1, 12.0), th, None) == "blunder"
    # rare at your rank AND the usual pick costs points -> brilliant; an easy or unimportant best move is just best
    assert label_move(_row(1, True, .5, .5, 0, True, 0.02), th, 3.0) == "brilliant"
    assert label_move(_row(1, True, .5, .5, 0, True, 0.40), th, 3.0) == "best"
    assert label_move(_row(1, True, .5, .5, 0, True, 0.02), th, 0.5) == "best"


def test_game_report_turning_point():
    from goreport.game_report import decisive_move

    # your win chance: 60% -> you drop to 30% on move 3 and never recover
    rows = [_row(1, True, .6, .6), _row(2, False, .4, .4), _row(3, True, .6, .3, 8.0), _row(4, False, .7, .7),
            _row(5, True, .3, .2)]
    outcome, r = decisive_move(rows)
    assert outcome == "lost" and r["move_number"] == 3
    # you went ahead on the opponent's mistake at move 2 and stayed there
    rows = [_row(1, True, .4, .4), _row(2, False, .6, .2, 9.0), _row(3, True, .8, .8)]
    outcome, r = decisive_move(rows)
    assert outcome == "won" and r["move_number"] == 2


def _srow(n, me, wr_b, wr_a, move="D4", best="D4", pv=None, loss=0.0):
    return {"move_number": n, "is_me": me, "color": "B" if n % 2 else "W", "move": move, "best_move": best,
            "best_pv": pv or [best], "point_loss": loss, "winrate_before": wr_b, "winrate_after": wr_a,
            "lead_before": 0.0, "lead_after": 0.0}


def _board(size, black=(), white=()):
    from sgfmill import boards

    from goreport.board import gtp_to_rc
    b = boards.Board(size)
    for col, pts in (("b", black), ("w", white)):
        for v in pts:
            r, c = gtp_to_rc(v)
            b.play(r, c, col)
    return b


def test_safety_groups_join_diagonals_unless_cut():
    from goreport.safety import groups

    b = _board(9, black=["C3", "D4"])
    assert [g["stones"] for g in groups(b, 9, "B")] == [["C3", "D4"]]
    b = _board(9, black=["C3", "D4"], white=["C4", "D3"])   # both links taken: two groups
    assert sorted(g["stones"] for g in groups(b, 9, "B")) == [["C3"], ["D4"]]


def test_safety_open_cut_found_and_atari_cut_ignored():
    from goreport.safety import groups, open_cuts

    # Black C3 C4 and E3 E4 with D3 empty, D4 white: White can cut at D3 with two liberties
    b = _board(9, black=["C3", "C4", "E3", "E4"], white=["D4"])
    near = set().union(*(g["rc"] for g in groups(b, 9, "B")))
    assert "D3" in open_cuts(b, 9, "B", near)
    # with D2 black too, a white stone at D3 would be in atari: not an open cut
    b = _board(9, black=["C3", "C4", "E3", "E4", "D2"], white=["D4"])
    near = set().union(*(g["rc"] for g in groups(b, 9, "B")))
    assert "D3" not in open_cuts(b, 9, "B", near)


def test_safety_safe_move_prefers_a_near_candidate():
    from goreport.safety import safe_move

    row = {"best_move": "Q16"}
    pos = {"top_moves": [{"move": "Q16", "score_lead_b": 5.0}, {"move": "D5", "score_lead_b": 4.2},
                         {"move": "E3", "score_lead_b": 1.0}]}
    assert safe_move(row, pos, ["C3", "D3", "D4"], "B") == "D5"    # within 1.5 points and next to the group
    pos["top_moves"][1]["score_lead_b"] = 2.0
    assert safe_move(row, pos, ["C3", "D3", "D4"], "B") == "Q16"   # too costly: keep the best move


def test_group_rules_keep_the_style_checks():
    from goreport.coach_writer import validate
    from goreport.safety_notes import GROUP_RULES

    assert "NO numbers" in GROUP_RULES and "weak_group" in GROUP_RULES
    fact = {"size": 9, "your_move": "G7", "best_move": "D3", "best_line": [{"move": "D3", "color": "B", "captures": []}],
            "punish_line": [{"move": "D3", "color": "W", "captures": []}],
            "territory_map_flips": {"became_theirs": ["C3", "C4"], "became_yours": []}}
    from goreport.coach import ascii_board
    fact["board"] = ascii_board(_board(9, black=["C3", "C4"], white=["E5"]), 9)
    note = {"lesson": "Fix the cut first", "best_len": 1, "punish_len": 1, "extra_marks": [], "shade": True,
            "group_stones": ["C3"],
            "text": "Your stones at C3 and C4 had a cut at D3. G7 is far away, so White cuts with 1 at D3 (second board) "
                    "and the shaded group has to run. 1 at D3 for you connects everything and keeps the group safe. "
                    "Before you play elsewhere, check your weak groups for cuts."}
    assert validate(note, fact) == []
    bad = dict(note, text=note["text"] + " A 20k loses this group 40% of the time.")
    assert any("statistics" in e for e in validate(bad, fact))


def test_reason_of_counts_each_move_once_in_priority_order():
    from goreport.report_why import reason_of, reason_totals

    assert reason_of(["own_group_unsettled", "smaller_area"], ["best:cut"]) == "group"
    assert reason_of(["smaller_area"], ["best:connection"]) == "cut"
    assert reason_of(["smaller_area"], []) == "small"
    assert reason_of(["hane"], []) == "other"
    t = reason_totals([{"reason": "other", "point_loss": 9}, {"reason": "small", "point_loss": 3},
                       {"reason": "cut", "point_loss": 5}])
    assert [k for k, *_ in t] == ["cut", "small", "other"]   # biggest first, Other always last


def test_group_stones_required_and_expanded():
    from goreport.coach import ascii_board, group_points
    from goreport.coach_writer import validate

    fact = {"size": 9, "your_move": "G7", "best_move": "D3", "best_line": [{"move": "D3", "color": "B", "captures": []}],
            "punish_line": [], "territory_map_flips": {"became_theirs": [], "became_yours": []},
            "board": ascii_board(_board(9, black=["C3", "C4", "D5"], white=["F5"]), 9)}
    assert group_points(fact, ["C3"]) == ["C3", "C4", "D5"]          # diagonal link joins D5
    assert group_points(fact, ["D3"]) == ["D3"]                      # a numbered move stands for itself
    text = ("Your group at C3 is thin. 1 at D3 makes it solid, and G7 is too far away to help. " * 2).strip()
    note = {"lesson": "x", "text": text, "best_len": 1, "punish_len": 0, "extra_marks": [], "shade": False,
            "group_stones": []}
    assert any("group_stones" in e for e in validate(note, fact))
    assert validate(dict(note, group_stones=["C4"]), fact) == []
    assert any("not: E9" in e for e in validate(dict(note, group_stones=["E9"]), fact))


def test_corner_side_center():
    from goreport.proverb import area_of, check

    assert area_of("D4", 19)[0] == "corner" and area_of("K4", 19)[0] == "side" and area_of("K10", 19)[0] == "center"
    assert area_of("F6", 19)[0] == "corner" and area_of("G6", 19)[0] == "side" and area_of("D4", 9) is None
    # three corners taken, the lower-left one (D4) open: a side move is flagged only when the better move is D4
    taken = [(15, 15), (15, 3), (3, 15)]          # Q16, D16, Q4 as (row, col)
    c = check(taken, 19, "K16", "D4")
    assert c["mine"] == "side" and c["best"] == "corner" and c["flagged"]
    assert c["text"] == "Corner first: the corner at D4 was still empty, and you played on the side."
    assert "A1" in c["shade"] and "F6" in c["shade"] and "G6" not in c["shade"] and "Q4" not in c["shade"]
    assert not check(taken, 19, "K16", "R10")["flagged"]           # better move on another side: no lesson
    assert check(taken, 19, "K16", "R10")["broke"]
    # a corner with one stone is still open (enclose or approach); with two it is taken
    assert check(taken, 19, "K16", "R6")["text"] == "Corner first: the corner at R6 had only one stone, and you played on the side."
    assert not check(taken + [(5, 16)], 19, "K16", "R3")["flagged"]   # Q4 + R6: that corner is taken
    # all corners settled, a side open: center move flagged when the better move is on that open side
    corners = [(15, 15), (15, 3), (3, 15), (3, 3), (16, 16), (16, 2), (2, 16), (2, 2)]
    c = check(corners + [(15, 9), (16, 9), (9, 15), (9, 16), (9, 3), (9, 2)], 19, "K10", "K4")
    assert c["flagged"] and c["text"].startswith("Side before center: the side at K4 was still empty")


def test_pages_for_other_players_go_to_their_own_folder():
    from goreport.game_report import page_name, pages_dir
    g = {"date": "2026-11-27", "game_id": "abc", "me": {"color": "B"},
         "players": {"B": {"name": "Alice"}, "W": {"name": "Bob"}}}
    root = Path("/r")
    assert pages_dir(root) == root / "reports" / "games"
    assert pages_dir(root, "Bob") == root / "reports" / "for-others"
    assert page_name(g, "Bob") == "2026-11-27-bob-abc-for-bob.html"
