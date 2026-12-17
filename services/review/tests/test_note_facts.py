"""The code writes the facts of a note, the model only picks them by number and joins them."""

from test_claims import _fact

from goreport.coach_writer import from_answer, prompt_for, validate, write_notes
from goreport.note_facts import assemble, catalogue, phrases

PLAN = "[1] It was far from the fight. [2] [4] So the fight mattered more."   # for _fact(), no slip


def _ids(cat, start):
    return next(f["id"] for f in cat if f["text"].startswith(start))


def test_every_fact_is_a_true_sentence():
    for f in (_fact(), _fact(previous_loss=8.0)):
        cat = catalogue(f)
        better = _ids(cat, "The better move")
        for c in cat:
            plan = " ".join(f"[{n}]" for n in sorted({better, c["id"]})) + " A calm note needs a few more words. " * 3
            note, errs = assemble(plan, "Look at the fight first", cat, f)
            assert errs == [] and validate(note, f) == [], c["text"]


def test_the_plan_becomes_the_note_and_sets_the_boards():
    f = _fact(previous_loss=8.0)
    cat = catalogue(f)
    assert cat[0]["text"] == "White's last move at G7 was a mistake, and this was the moment to punish it."
    assert cat[0]["must"]
    note, errs = assemble("[2] It was far from the fight. [3] [5] So the fight mattered more.",
                          "Look at the fight first", cat, f)
    assert errs == []
    # the opponent's slip has to be in the note: it goes first when the plan leaves it out
    assert note["text"] == ("White's last move at G7 was a mistake, and this was the moment to punish it. You played H2 "
                            "in the lower right corner. It was far from the fight. The better move is 1 at E4 in the "
                            "center: it puts White's D4 in atari. After H2, White plays 1 at E4 (second board), which "
                            "reaches around your D5 and sits solidly next to White's D4. So the fight mattered more.")
    assert note["best_len"] == 1 and note["punish_len"] == 1
    assert note["extra_marks"] == ["D4", "D5", "G7"] and note["shade"] is False
    assert validate(note, f) == []


def test_facts_inside_a_sentence_read_on():
    f = _fact()
    cat = catalogue(f)
    note, _ = assemble("[1] Instead, [2], so White can't run.", "x", cat, f)
    assert "Instead, the better move is 1 at E4 in the center: it puts White's D4 in atari, so White" in note["text"]
    # a fact cited at the end of the model's own sentence starts a sentence of its own
    note, _ = assemble("[1] It was the wrong area [2]. So White can run.", "x", cat, f)
    assert "It was the wrong area. The better move is 1 at E4" in note["text"]


def test_own_words_never_carry_a_fact():
    f = _fact()
    cat = catalogue(f)
    # a point no fact names
    _, errs = assemble("[1] [2] Then A9 matters.", "x", cat, f)
    assert any("(A9) that no fact you used names" in e for e in errs)
    # numbers
    _, errs = assemble("[1] [2] Three things go wrong after 2 moves.", "x", cat, f)
    assert any("numbers (2)" in e for e in errs)
    # a retyped fact, a run-on and a claim about a move are left out
    note, errs = assemble("[1] You played H2 far away. [2] puts it in atari. White has no answer. [4] "
                          "That connects White.", "x", cat, f)
    assert errs == []
    assert "H2 far away" not in note["text"] and "puts it in atari." not in note["text"]
    assert "That connects" not in note["text"] and "White has no answer." in note["text"]
    assert note["dropped"] == ["You played H2 far away.", "puts it in atari.", "That connects White."]


def test_plans_that_cannot_be_used():
    f = _fact()
    cat = catalogue(f)
    assert any("no fact 9" in e for e in assemble("[2] [9]", "x", cat, f)[1])
    assert any("fact 2 is used more than once" in e for e in assemble("[2] [2]", "x", cat, f)[1])
    assert any("use fact [2]" in e for e in assemble("[1] [4]", "x", cat, f)[1])
    many = catalogue(_fact(previous_loss=8.0))
    assert assemble("[2, 3] [4] [5] [6]", "x", many, _fact(previous_loss=8.0))[1] == []
    assert any("use at most" in e for e in assemble("[1] [2] [3] [4] [5] [6] [7]",
                                                     "x", many + [dict(many[-1], id=7)], _fact(previous_loss=8.0))[1])


def test_purposes_in_plain_words():
    does = ["the White chain at C12 is down to 1 liberty", "C13 sits between 2 separate White chains: C12, B13/B14",
            "C13 is played solidly next to Black D13"]
    got = phrases(does, "B", "C13")
    assert [p for _, p, _ in got] == ["puts White's C12 in atari", "cuts C12 off from B13",
                                      "sits solidly next to your D13"]
    from goreport.note_facts import _does
    # what an atari names is all in atari, so the cut becomes its own sentence
    assert _does(does, "B", "C13")[0] == "puts White's C12 in atari. It also cuts C12 off from B13"
    ladder = ["the White chain at A7 is down to 1 liberty", "the White chain at A7 is caught in a ladder and captured"]
    assert _does(ladder, "B", "A6")[0] == "catches White's A7 in a ladder"
    assert _does(["1 White stone removed at R2", "R1 is played directly against White R2"], "B", "R1")[0] == \
        "captures R2"


def test_the_writer_sends_back_what_failed_and_keeps_the_note(tmp_path):
    f = _fact()
    answers = iter([{"text": "[1] [2] Then A9 matters.", "lesson": "Look at the fight first"},
                    {"text": PLAN, "lesson": "Look at the fight first"}])
    prompts = []

    def runner(p):
        prompts.append(p)
        return next(answers)

    notes = write_notes([f], tmp_path / "n.json", runner, "model", log=lambda *a: None)
    assert notes[0]["author"] == "model" and notes[0]["text"].startswith("You played H2")
    assert "[2] The better move is 1 at E4" in prompts[0] and "A9" in prompts[1]
    assert notes[0]["plan"] == PLAN


def test_a_long_lesson_is_replaced_and_points_in_it_refused():
    f = _fact()
    note, errs = from_answer({"text": PLAN, "lesson": "Your move was far from the fight, but the fight in the center "
                                                      "mattered more than anything"}, f)
    assert errs == [] and note["lesson"] == "Look for a move that puts stones in atari"
    assert from_answer({"text": PLAN, "lesson": "Play E4"}, f)[1] == ["the lesson names points: write the habit in "
                                                                      "words only"]
    assert from_answer({"text": 3}, f)[0] is None


def test_the_prompt_has_the_facts_and_the_story_but_not_the_raw_data():
    f = dict(_fact(previous_loss=8.0), player_rank="11k")
    p = prompt_for(f)
    assert "writing a short note for an 11 kyu player" in p
    assert "[1] White's last move at G7 was a mistake" in p and "(must use)" in p
    assert "best_line_purposes" not in p and "X = Black" not in p
    assert "Story for this moment: what the move played did" in p
    assert "the opponent's group was weak" in prompt_for(dict(f, moment_type="missed_attack"))


def test_facts_keep_story_order_with_their_words():
    f = _fact()
    cat = catalogue(f)
    note, errs = assemble("[4] White gets the center. [1] It was far away. [2]", "x", cat, f)
    assert errs == []
    assert note["text"].index("You played H2") < note["text"].index("It was far away") \
        < note["text"].index("The better move") < note["text"].index("After H2") < note["text"].index("White gets")
