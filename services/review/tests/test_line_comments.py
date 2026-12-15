import json

from goreport import line_comments as lc


def _fact():
    return {"game_id": "g-b", "move_number": 30, "you": "B", "player_rank": "12k", "size": 9, "board": "",
            "your_move": "G7", "best_move": "D5",
            "best_line": [{"move": "D5", "color": "B"}, {"move": "C4", "color": "W"}, {"move": "C5", "color": "B"}],
            "punish_line": [{"move": "D5", "color": "W"}, {"move": "E4", "color": "B"}],
            "best_line_purposes": [{"n": 1, "move": "D5", "does": ["joins two Black chains"]},
                                   {"n": 2, "move": "C4", "does": ["played directly against Black D5"]},
                                   {"n": 3, "move": "C5", "does": ["puts the White stone at C4 in atari"]}],
            "punish_line_purposes": [{"n": 1, "move": "D5", "does": ["cuts Black E5 from C5"]},
                                     {"n": 2, "move": "E4", "does": []}]}


def _note():
    return {"text": "D5 was the vital point.", "best_len": 3, "punish_len": 2}


def test_line_facts_say_who_plays_and_drop_contact_only_facts():
    lf = lc.line_facts(_fact(), _note())
    assert [m["by"] for m in lf["better_line"]] == ["you (Black)", "your opponent (White)", "you (Black)"]
    assert lf["better_line"][1]["does"] == []          # "played directly against" says nothing a reader needs
    assert lf["after_line"][0] == {"n": 1, "point": "D5", "by": "your opponent (White)", "captures": [],
                                   "does": ["cuts Black E5 from C5"]}


def test_blank_comments_are_fine_and_filler_is_refused():
    f, note = _fact(), _note()
    lf = lc.line_facts(f, note)
    good = {"better": ["With D5 your stones on the left are one group.", "", ""],
            "after": ["After D5, your E5 stone has to run.", ""]}
    assert lc.validate(good, lf, f, note) == []
    bad = {"better": ["", "White answers at C4.", ""], "after": ["", ""]}
    assert any("does nothing that needs explaining" in e for e in lc.validate(bad, lf, f, note))
    assert any("needs exactly 2" in e for e in lc.validate({"better": ["", "", ""], "after": [""]}, lf, f, note))


def test_comments_follow_the_note_rules():
    f, note = _fact(), _note()
    lf = lc.line_facts(f, note)
    errs = lc.validate({"better": ["D5 gains 4 points and the initiative.", "", "C5 reaches around C4 to J9/A1."],
                        "after": ["", ""]}, lf, f, note)
    joined = "; ".join(errs)
    assert "no numbers" in joined and "guess" in joined and "slashes" in joined and "plain words" in joined
    assert "not on the board: J9, A1" in joined


def test_at_most_two_comments_a_line():
    f, note = _fact(), _note()
    f["best_line"] *= 2
    f["best_line_purposes"] = [{"n": i, "does": ["captures a stone"]} for i in range(1, 7)]
    note["best_len"] = 6
    lf = lc.line_facts(f, note)
    many = {"better": ["After D5, the corner is safe."] * 3 + ["", "", ""], "after": ["", ""]}
    assert any("has 3 comments" in e for e in lc.validate(many, lf, f, note))


def test_written_once_then_cached_and_rewritten_when_the_note_changes(tmp_path):
    path = tmp_path / "line_comments" / "g-b.json"
    calls = []

    def make_runner(schema):
        assert schema["properties"]["better"]["items"]["properties"]["n"]["maximum"] == 3
        def run(prompt):
            calls.append(prompt)
            if len(calls) == 1:   # the first answer fails a check; the retry is told why
                return {"better": [{"n": 1, "comment": "D5 is worth 3 points."}], "after": []}
            return {"better": [{"n": 1, "comment": "With D5 your stones are one group. "}], "after": []}
        return run

    got = lc.write_comments([(_fact(), _note())], path, make_runner, "test")
    assert got[30]["better"] == ["With D5 your stones are one group.", "", ""] and len(calls) == 2
    assert "failed these checks" in calls[1]
    assert json.loads(path.read_text())[0]["author"] == "test"

    assert lc.write_comments([(_fact(), _note())], path, make_runner, "test")[30]["better"][0] == "With D5 your stones are one group."
    assert len(calls) == 2                         # cached
    assert lc.write_comments([(_fact(), dict(_note(), text="Changed."))], path, None, "test") == {}


def test_attach_skips_moments_without_a_note(tmp_path):
    moments = [{"move_number": 30, "note": None}]
    lc.attach(moments, {30: _fact()}, {30: _note()}, tmp_path, {"game_id": "g-b"}, {}, write=False)
    assert "better_comments" not in moments[0]


def test_sparse_answers_become_one_entry_per_move_and_must_name_their_move():
    f, note = _fact(), _note()
    lf = lc.line_facts(f, note)
    got = lc.per_move({"better": [{"n": 3, "comment": " C5 puts White C4 in atari."}], "after": []}, lf)
    assert got == {"errors": [], "better": ["", "", "C5 puts White C4 in atari."], "after": ["", ""]}
    bad = lc.per_move({"better": [{"n": 4, "comment": "x"}, {"n": 1, "comment": "a"}, {"n": 1, "comment": "b"}],
                       "after": "none"}, lf)
    assert len(bad["errors"]) == 3
    # a comment in the wrong slot: it talks about C5 but sits on move 1, D5
    misplaced = {"better": ["With C5, White C4 cannot escape.", "", ""], "after": ["", ""]}
    assert any("must be about move 1, D5" in e for e in lc.validate(misplaced, lf, f, note))


def test_comments_that_only_say_what_the_board_shows_are_refused():
    f, note = _fact(), _note()
    lf = lc.line_facts(f, note)
    for text in ("D5 joins your stones.", "White answers at D5."):
        errs = lc.validate({"better": [text, "", ""], "after": ["", ""]}, lf, f, note)
        assert any("only says what the board shows" in e for e in errs), text
