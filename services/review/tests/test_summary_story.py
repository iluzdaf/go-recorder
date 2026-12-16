"""The summary's story checks: events at their own moves, areas held by the side the facts say."""

from goreport.game_summary import drop_wrong_sentences, story_errors, validate

FACTS = {
    "you_played": "White",
    "story": {
        "after_the_opening": {"around_move": 40, "you_hold": ["upper left"], "they_hold": ["lower left"],
                              "shared_or_undecided": ["top", "center"]},
        "big_swings": [
            {"moves": "50-75", "region": "upper right", "went": "your way", "size": "big"},
            {"moves": "100-117", "region": "top", "went": "your way", "size": "big",
             "what_happened": "a group of theirs there was lost"},
            {"moves": "120-136", "region": "left side", "went": "their way", "size": "medium"},
        ],
        "at_the_end": {"you_hold": ["upper left", "top", "right side", "bottom"],
                       "they_hold": ["left side", "center"], "shared_or_undecided": ["lower left", "upper right"]},
    },
}


def test_true_story_passes():
    text = ("You mixed high and low moves while your opponent played low. The upper right turned your way around "
            "moves 50 to 75, and your opponent's group in the top was lost around move 117. The turning point was "
            "move 144. The game ended with you holding the top, right side and bottom, while your opponent held "
            "the left side and center.")
    assert story_errors(text, FACTS) == []


def test_lost_group_at_the_turning_point_is_rejected():
    errs = story_errors("The turning point was move 144, when your opponent's group in the top was lost.", FACTS)
    assert len(errs) == 1 and "move 144" in errs[0] and "100-117" in errs[0]


def test_swing_the_wrong_way_is_rejected():
    errs = story_errors("Later the left side shifted back to you.", FACTS)
    assert len(errs) == 1 and "left side" in errs[0] and "your way" in errs[0]
    assert story_errors("Later the left side shifted to your opponent.", FACTS) == []


def test_areas_given_to_the_wrong_side_are_rejected():
    errs = story_errors("The game ended with you holding the top and the left side, while your opponent held the "
                        "lower left.", FACTS)
    assert any("left side" in e and "the other side's" in e for e in errs)
    assert any("lower left" in e and "shared or undecided" in e for e in errs)
    assert not any("gives the top" in e for e in errs)


def test_colour_names_count_as_sides():
    assert story_errors("At the end White held the top and Black held the center.", FACTS) == []
    assert story_errors("At the end Black held the top.", FACTS) != []


def test_opening_claims_use_the_opening_snapshot():
    assert story_errors("After the opening you held the upper left.", FACTS) == []
    assert story_errors("After the opening you held the lower left.", FACTS) != []


def test_mixed_clauses_and_unplaced_claims_are_left_alone():
    # whose area isn't clear, or no snapshot is named: nothing to check against
    assert story_errors("You took their top.", FACTS) == []
    assert story_errors("You held the left side for a while.", FACTS) == []


def test_validate_includes_story_errors():
    text = ("You played a balanced game while your opponent played low and fought often in the middle game. "
            "The turning point was move 144, when your opponent's group in the top was lost, and from then on you "
            "kept the lead. The game ended with you holding the upper left, top, right side and bottom, while your "
            "opponent held the left side and center.")
    assert any("move 144" in e for e in validate(text, FACTS))


def test_wrong_sentences_can_be_dropped_when_the_rest_passes():
    good = ("You mixed high and low moves while your opponent played low and fought in the middle of the board. "
            "The upper right turned your way around moves 50 to 75, and your opponent's group in the top was lost "
            "around move 117. The game ended with you holding the top, right side and bottom, while your opponent "
            "held the left side and center.")
    bad = " Later the left side shifted back to you."
    assert drop_wrong_sentences(good + bad, FACTS) == good
    assert drop_wrong_sentences(good, FACTS) is None              # nothing to drop
    assert drop_wrong_sentences("The left side shifted back to you. It was close.", FACTS) is None   # too short left


def test_each_part_of_a_sentence_keeps_its_own_direction_and_moves():
    # from the comparison run: both were true but failed the first version of the checks
    facts = {**FACTS, "story": {**FACTS["story"], "big_swings": FACTS["story"]["big_swings"] + [
        {"moves": "75-100", "region": "center", "went": "their way", "size": "medium"}]}}
    assert story_errors("The center went their way by move 100, and the upper right went your way around moves "
                        "50 to 75.", facts) == []
    assert story_errors("The game swung in the upper right around move 50, then in the top around move 100 when "
                        "their group was lost.", FACTS) == []
    assert story_errors("The game swung in the upper right around move 50 when their group was lost.", FACTS) != []
