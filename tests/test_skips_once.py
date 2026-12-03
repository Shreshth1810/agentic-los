"""Underwriting is asked once about the optional fields the RM marked not provided, not once per field (C3)."""

import pytest

from src.application.container import build_container


@pytest.fixture(scope="module")
def svc():
    return build_container().flow


def _case(*skipped):
    return {"status": "open", "stage": "credit_risk", "cam": {"state": "ready"}, "offered": {},
            "dp": {k: {"status": "skipped", "skipped_by": "Ananya Rao"} for k in skipped}}


def test_several_skips_are_one_question(svc):
    q = svc._next_question(_case("corporate_governance", "external_rating", "crilc_sma"))
    assert q["kind"] == "skips" and q["text"].startswith("3 optional fields") and "Ananya Rao" in q["text"]
    assert q["quick"] == ["Leave all as not provided", "Go through them"]


def test_going_through_them_asks_each(svc):
    case = _case("corporate_governance", "external_rating")
    case["offered"] = {"credit_risk": ["skips"]}
    assert svc._next_question(case)["kind"] == "dp"


def test_one_skip_is_asked_as_before(svc):
    q = svc._next_question(_case("corporate_governance"))
    assert q["kind"] == "dp" and q["ref"] == "corporate_governance"
