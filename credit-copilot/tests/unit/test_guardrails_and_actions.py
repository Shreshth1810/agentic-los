"""Code-correctness tests for the Credit Copilot's guardrails (no LLM, no LOS: the LOS is stubbed).

Agent *behaviour* is covered by `agents-cli eval run`; these check that the code-enforced rules
hold whatever the model does.
"""

import asyncio
from types import SimpleNamespace

import pytest
from google.genai import types

from app import tools
from app.figures import has_raw_code, unsupported_figures, words_for_codes


# ── the figure check ─────────────────────────────────────────────────────────
def test_figures_on_record_pass():
    record = '{"roe": "10.28%", "policy": "min 12%", "turnover": "₹18,915 Cr"}'
    assert (
        unsupported_figures("ROE 10.28% against min 12%; turnover ₹18,915 Cr", record)
        == []
    )


def test_rupee_amount_not_misread():
    # json.dumps without ensure_ascii=False writes ₹10.56 as ₹10.56, read as 910.56
    assert unsupported_figures("₹10.56 Cr", '{"x": "₹10.56 Cr"}') == []


def test_invented_figure_flagged():
    assert unsupported_figures("DSCR is 1.45x", '{"dscr": "1.19x"}') == ["1.45"]


def test_codes_become_words():
    assert words_for_codes("Failed HR_WILFUL_DEFAULTER") == "Failed wilful defaulter"
    assert has_raw_code("see STRUCT_BS_MISMATCH") and not has_raw_code("all clear")


# ── the action confirmation ──────────────────────────────────────────────────
VIEW = {
    "borrower_name": "Cipla Limited",
    "is_mine": True,
    "can_withdraw": False,
    "actions": [
        {"id": "approve", "label": "Recommend for Sanction", "enabled": True},
        {
            "id": "reject",
            "label": "Decline",
            "enabled": False,
            "blockers": ["CAM stale"],
        },
    ],
}


class FakeLos:
    def __init__(self):
        self.posts = []

    async def call(self, state, method, path, body=None):
        if method == "GET":
            return VIEW
        self.posts.append((path, body))
        return {"status": "open", "stage_label": "Sanctioning Authority"}


def ctx(invocation: str, said: str = "", state=None):
    return SimpleNamespace(
        state={} if state is None else state,
        invocation_id=invocation,
        user_content=types.Content(role="user", parts=[types.Part(text=said)]),
    )


@pytest.fixture
def los(monkeypatch):
    fake = FakeLos()
    monkeypatch.setattr(tools.los, "call", fake.call)
    return fake


def run(coro):
    return asyncio.run(coro)


def test_proposal_does_nothing_and_asks(los):
    c = ctx("inv1", "recommend it")
    out = run(tools.take_action("LOS-1", "approve", "ok", c))
    assert out["status"] == "needs_user_confirmation"
    assert "Recommend for Sanction on LOS-1" in out["ask_the_user"]
    assert los.posts == []


def test_cannot_confirm_in_the_same_turn(los):
    c = ctx("inv1", "yes")
    run(tools.take_action("LOS-1", "approve", "ok", c))
    out = run(tools.confirm_pending_action(c))
    assert out["status"] == "refused" and los.posts == []


def test_yes_in_next_turn_acts(los):
    state = {}
    run(tools.take_action("LOS-1", "approve", "ok", ctx("inv1", "recommend", state)))
    out = run(tools.confirm_pending_action(ctx("inv2", "Yes, go ahead", state)))
    assert out["status"] == "success"
    assert los.posts == [
        ("/cases/LOS-1/action", {"action": "approve", "comment": "ok"})
    ]
    assert state[tools.PENDING_KEY] is None  # one confirmation covers one action


@pytest.mark.parametrize("reply", ["no", "yes but wait", "not now", "what does it do?"])
def test_anything_but_yes_cancels(los, reply):
    state = {}
    run(tools.take_action("LOS-1", "approve", "ok", ctx("inv1", "recommend", state)))
    out = run(tools.confirm_pending_action(ctx("inv2", reply, state)))
    assert out["status"] == "cancelled" and los.posts == []


def test_no_pending_action_refused(los):
    out = run(tools.confirm_pending_action(ctx("inv2", "yes")))
    assert out["status"] == "refused" and los.posts == []


def test_blocked_or_unavailable_action_never_proposed(los):
    assert (
        run(tools.take_action("LOS-1", "reject", "x", ctx("i")))["status"] == "refused"
    )
    assert (
        run(tools.take_action("LOS-1", "sanction", "x", ctx("i")))["status"]
        == "refused"
    )
    assert run(tools.withdraw_case("LOS-1", "x", ctx("i")))["status"] == "refused"
    assert los.posts == []
