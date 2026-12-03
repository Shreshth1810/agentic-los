"""A commercial bureau report carries a CMR rank, not a score: the rank fills the bureau score so the RM is not asked."""

from src.engines.cam_fact_builder import _bureau_score


def test_a_cmr_rank_fills_the_bureau_score():
    assert _bureau_score({"cmr_rank": "CMR-3"}) == "CMR-3" and _bureau_score({"cmr_rank": "4"}) == "CMR-4"
    assert _bureau_score({"cmr_rank": "CMR-10"}) == "CMR-10"


def test_a_numeric_score_wins_and_nothing_is_invented():
    assert _bureau_score({"credit_score": 745, "cmr_rank": "CMR-2"}) == 745
    assert _bureau_score({}) is None and _bureau_score({"cmr_rank": "Not available"}) is None
