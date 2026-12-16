"""What a note says has to be true on the board: colours, ataris, captures, cuts, where, which board."""

from goreport.claims import claim_errors, describe, grounded, in_region
from goreport.coach import add_move_context, ascii_board, line_purposes, play_line
from goreport.coach_writer import TEMPLATE_AUTHOR, fill_missing, template_note, validate

# 9x9. White's D4 has Black stones on two sides; Black (the player) plays H2 far away at move 5.
# The better move, E4, puts D4 in atari; after H2, White extends with E4 and connects.
MOVES = [("B", "C4"), ("W", "D4"), ("B", "D5"), ("W", "G7"), ("B", "H2")]
GAME = {"game_id": "g", "board_size": 9, "setup": {"B": [], "W": []},
        "moves": [{"color": c, "gtp": v} for c, v in MOVES]}


def _fact(previous_loss: float = 0.0):
    from goreport.board import replay
    board = next(b.copy() for k, (b, _) in enumerate(replay(9, GAME["setup"], GAME["moves"])) if k == 4)
    after = board.copy()
    after.play(1, 7, "b")   # H2
    f = {"game_id": "g", "move_number": 5, "size": 9, "you": "B", "your_move": "H2", "best_move": "E4",
         "best_line": play_line(board, "B", ["E4", "D3"]), "punish_line": play_line(after, "W", ["E4", "F4"]),
         "board": ascii_board(board, 9), "territory_map_flips": {"became_theirs": [], "became_yours": []},
         "confirmed_loss_200_visits": 5.0}
    f["best_line_purposes"] = line_purposes(GAME, 5, "B", f["best_line"])
    f["punish_line_purposes"] = line_purposes(GAME, 5, "W", f["punish_line"], after_move="H2")
    add_move_context(f, GAME, {"move": "G7", "is_me": False, "point_loss": previous_loss})
    return f


def _note(text, **kw):
    return {"lesson": "Look for the biggest move", "text": text, "best_len": 2, "punish_len": 2, "extra_marks": [],
            "shade": False, "group_stones": [], **kw}


def test_true_claims_pass():
    f = _fact()
    text = ("You played H2 in the lower right corner. The better move is 1 at E4: it puts D4 in atari. "
            "White runs with 2 at D3. After H2, White plays 1 at E4 (second board), which connects White's D4.")
    assert claim_errors(_note(text), f) == []


def test_wrong_colour():
    errs = claim_errors(_note("1 at E4 attacks Black's D4."), _fact())
    assert any("the stone at D4 is White" in e for e in errs)


def test_atari_from_the_wrong_move_or_on_the_wrong_stones():
    f = _fact()
    assert any("D3 doesn't put stones in atari" in e for e in claim_errors(_note("2 at D3 puts D4 in atari."), f))
    assert any("C4 is not in atari after E4" in e
               for e in claim_errors(_note("1 at E4 puts C4 and D4 in atari."), f))


def test_capture_and_cut_need_the_purposes():
    f = _fact()
    assert any("doesn't capture" in e for e in claim_errors(_note("1 at E4 captures D4."), f))
    assert any("doesn't cut" in e for e in claim_errors(_note("1 at E4 cuts White apart."), f))
    assert any("say what the move did" in e for e in claim_errors(_note("H2 captured nothing."), f))


def test_where():
    f = _fact()
    assert any('"upper left corner"' in e for e in claim_errors(_note("You played H2 in the upper left corner."), f))
    assert in_region("H2", ("lower", "right"), 9) and not in_region("H2", ("left",), 9)
    assert describe("C3", 19) == "the lower left corner" and describe("K10", 19) == "the center"
    assert describe("Q10", 19) == "the right side" and f["where"]["H2"] == "the lower right corner"


def test_one_board_per_sentence_and_after_starts_the_second_board():
    f = _fact()
    assert any("mixes the two boards" in e for e in claim_errors(_note("Black plays 2 at D3, and 2 at F4."), f))
    errs = claim_errors(_note("After H2, White plays D3 and gets the corner."), f)
    assert any('"D3" isn\'t what happens after H2' in e for e in errs)


def test_toward_a_far_point_and_shading():
    f = _fact()
    assert any("far from A9" in e for e in claim_errors(_note("You played H2. It extends toward A9."), f))
    assert any("nothing is shaded" in e for e in claim_errors(_note("White takes the shaded points."), f))


def test_lessons_and_habits_from_this_position():
    f = _fact()
    assert grounded("Look for captures first", f) == ["capture stones"]
    assert grounded("Look for a move that puts stones in atari", f) == []
    body = ("You played H2 in the lower right corner. The better move is 1 at E4: it puts D4 in atari. White runs "
            "with 2 at D3. After H2, White plays 1 at E4 (second board), which connects White's D4. Look at the "
            "stones near your last move first.")
    assert validate(_note(body, lesson="Look at the fight first", extra_marks=["D4"]), f) == []
    assert any("the lesson is about" in e for e in validate(_note(body, lesson="Look for captures first",
                                                                  extra_marks=["D4"]), f))


def test_the_opponents_slip_is_named():
    f = _fact(previous_loss=8.0)
    assert f["their_last_move"] == {"move": "G7", "was_a_big_mistake": True}
    body = ("You played H2 in the lower right corner. The better move is 1 at E4: it puts D4 in atari. White runs "
            "with 2 at D3. After H2, White plays 1 at E4 (second board), which connects White's D4. Look at the "
            "stones near your last move first.")
    assert any("G7, was a big mistake" in e for e in validate(_note(body, extra_marks=["D4"]), f))
    ok = "White's last move at G7 was a mistake, and E4 punishes it. " + body
    assert validate(_note(ok, extra_marks=["D4", "G7"]), f) == []


def test_plain_note_from_the_facts_passes_and_fills_gaps():
    f = _fact(previous_loss=8.0)
    t = template_note(f)
    assert t is not None and validate(t, f) == []
    assert t["text"].startswith("White's last move at G7 was a mistake")
    assert "1 at E4: it puts D4 in atari" in t["text"]
    filled = fill_missing({5: f}, {})
    assert filled[5]["author"] == TEMPLATE_AUTHOR and filled[5]["text"] == t["text"]
    assert fill_missing({5: f}, {5: {"text": "kept"}})[5] == {"text": "kept"}


def test_writer_falls_back_to_the_plain_note_and_retries_it_later(tmp_path):
    from goreport.coach_writer import write_notes

    f = _fact()
    wrong = _note("1 at E4 captures D4. " + "word " * 40)
    notes = write_notes([f], tmp_path / "n.json", lambda p: wrong, "model", log=lambda *a: None)
    assert notes[0]["author"] == TEMPLATE_AUTHOR and "captures" not in notes[0]["text"]
    good = _note("You played H2 in the lower right corner. The better move is 1 at E4: it puts D4 in atari. White "
                 "runs with 2 at D3. After H2, White plays 1 at E4 (second board), which connects White's D4. Look "
                 "at the stones near your last move first.", extra_marks=["D4"])
    again = write_notes([f], tmp_path / "n.json", lambda p: good, "model", log=lambda *a: None)
    assert again[0]["author"] == "model"


def test_long_lesson_is_repaired_not_rejected():
    from goreport.coach_writer import lesson_for, repair

    f = _fact()
    text = "word " * 40
    fixed = repair({"lesson": text, "text": "short"}, f)
    assert fixed["text"] == text and fixed["lesson"] == lesson_for(f) == "Look for a move that puts stones in atari"
    assert repair({"lesson": "Short habit", "text": "x"}, f) == {"lesson": "Short habit", "text": "x"}


def test_field_names_and_copied_example_lessons_are_rejected():
    from goreport.coach_writer import copied_lessons

    f = _fact()
    body = ("You played H2 in the lower right corner. The better move is 1 at E4: it puts D4 in atari. White runs "
            "with 2 at D3. After H2, White plays 1 at E4 (second board), which connects White's D4. Look at the "
            "stones near your last move first.")
    assert any("names fields" in e for e in validate(_note(body + " See D4 (extra_marks).", extra_marks=["D4"]), f))
    assert copied_lessons("When you're ahead, close the gaps before small moves like this.") == [
        "When ahead, close the gaps before small captures"]
    assert copied_lessons("Look at the stones near your last move first.") == []
