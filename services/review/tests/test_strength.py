import math
from pathlib import Path

from goreport.ingest import load_side
from goreport.strength import fit, mean_log_prob


def test_fit_picks_best_profile_and_keeps_close_neighbours():
    scores = {"20k": -3.0, "17k": -2.9, "14k": -2.80, "11k": -2.82, "8k": -2.95, "5k": -3.2}
    est = fit(scores)
    assert est["rank"] == "14k"
    assert (est["weakest"], est["strongest"]) == ("14k", "11k")
    assert est["label"] == "about 14k to 11k"


def test_fit_single_profile_says_about():
    est = fit({"20k": -3.0, "17k": -2.5, "14k": -3.0})
    assert est["label"] == "about 17k"


def test_fit_weakest_profile_reads_as_or_weaker():
    assert fit({"20k": -2.0, "17k": -2.5})["label"] == "20k or weaker"
    assert fit({"20k": -2.0, "17k": -2.01, "14k": -2.5})["label"] == "17k or weaker"


def test_fit_without_scores_is_none():
    assert fit({}) is None


def test_mean_log_prob_skips_passes_and_missing_policies():
    size = 9
    pol = [0.0] * (size * size + 1)
    pol[(size - 5) * size + 4] = 0.5   # E5
    got = mean_log_prob([pol, None, pol], ["E5", "E5", "pass"], size)
    assert math.isclose(got, math.log(0.5))
    assert mean_log_prob([None], ["E5"], size) is None


def test_load_side_reviews_either_player_without_aliases(tmp_path: Path):
    p = tmp_path / "g.sgf"
    p.write_text("(;GM[1]FF[4]SZ[9]PB[Alice]PW[Bob]BR[12k]KM[6.5];B[dd];W[ee];B[de])")
    b, w = load_side(p, "B"), load_side(p, "W")
    assert b["base_game_id"] == w["base_game_id"] and b["game_id"] != w["game_id"]
    assert b["game_id"].endswith("-b") and w["game_id"].endswith("-w")
    assert b["me"] == {"color": "B", "name": "Alice", "rank": "12k", "rank_source": "sgf"}
    assert w["me"]["rank"] is None and w["me"]["rank_source"] is None


def test_page_name_without_a_date_has_no_none():
    from goreport.game_report import page_name
    g = {"date": None, "game_id": "abc-b", "me": {"color": "B"}, "players": {"B": {"name": "Alice"}, "W": {"name": "Bob"}}}
    assert page_name(g) == "bob-abc-b.html"


def test_notes_are_pitched_at_the_players_level():
    from goreport.coach_writer import RULES, level_words, prompt_for
    from goreport.game_summary import RULES as SUMMARY_RULES
    assert level_words("14k") == "a 14 kyu" and level_words("2d") == "a 2 dan" and level_words("8k") == "an 8 kyu" and level_words(None) == "a beginner"
    assert "{level}" in RULES and "{level}" in SUMMARY_RULES and "22 kyu" not in RULES
    fact = {"you": "B", "board": ".", "player_rank": "11k"}
    p = prompt_for(fact, [])
    assert "writing for an 11 kyu player" in p and "{level}" not in p
