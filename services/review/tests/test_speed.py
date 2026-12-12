from goreport.analyze import compact, policy_index
from goreport.safety import MAX_PLAYOUTS, decided


def test_clear_spots_stop_after_one_round():
    assert decided("weakened", 0.0, 0.0, 8)            # never dies either way: nothing to show
    assert decided("weakened", 1.0, 0.0, 8)            # always dies after the move, never after the safe move
    assert not decided("weakened", 0.25, 0.375, 8)     # noisy after one round: a real weak group can look like this
    assert decided("missed_attack", 0.5, 0.0, 8)       # the attack makes it die less: not a missed attack


def test_close_calls_get_more_playouts_up_to_the_cap():
    assert not decided("weakened", 0.25, 0.0, 8)       # 2 of 8 more deaths: near the bar, play on
    assert not decided("weakened", 0.25, 0.0, 16)
    assert decided("weakened", 0.25, 0.0, MAX_PLAYOUTS)


def test_overcautious_asks_if_the_group_was_safe_anyway():
    assert decided("overcautious", 0.0, 0.0, 16)
    assert not decided("overcautious", 0.0, 0.125, 8)


def test_shared_search_takes_human_probabilities_from_the_side_pass():
    size = 9
    game = {"board_size": size, "moves": [{"gtp": "E5"}]}
    hp = [0.0] * (size * size + 1)
    hp[policy_index("E5", size)] = 0.6
    hp[policy_index("C3", size)] = 0.3
    resp = {"turnNumber": 0, "rootInfo": {"winrate": 0.5, "scoreLead": 0.0, "visits": 10},
            "moveInfos": [{"move": "C3", "order": 0, "visits": 6, "winrate": 0.5, "scoreLead": 0.0, "prior": 0.4}]}
    out = compact(resp, game, hp)
    assert out["top_moves"][0]["human_prior"] == 0.3
    assert out["played"]["human_prior"] == 0.6 and out["played"]["human_prior_rank"] == 1
    assert compact(resp, game)["played"]["human_prior"] is None


def test_deep_pass_copies_first_pass_positions_in_katago_field_names():
    from goreport.deep import from_first_pass
    pos = {"turn": 3, "winrate_b": 0.6, "score_lead_b": 2.5, "visits": 100, "ownership": [0.9, -0.2],
           "top_moves": [{"move": "D4", "visits": 60, "winrate_b": 0.61, "score_lead_b": 2.6, "prior": 0.3, "pv": ["D4", "Q16"]}]}
    d = from_first_pass(pos)
    assert d["rootInfo"] == {"visits": 100, "winrate": 0.6, "scoreLead": 2.5}
    assert d["moveInfos"][0] == {"move": "D4", "order": 0, "visits": 60, "winrate": 0.61, "scoreLead": 2.6,
                                 "prior": 0.3, "pv": ["D4", "Q16"]}
    assert d["ownership"] == [0.9, -0.2]
    assert from_first_pass({"winrate_b": 0.5, "score_lead_b": 0}) is None   # older analysis without ownership
