"""Credit Copilot as the help guide (src/flow/help_guide.py): routing, topic search, offline answers, live blockers."""

from src.flow import help_guide as hg

STAGES = [
    {"id": "rm", "role": "rm", "label": "Origination", "short": "Origination", "sla_hours": 48,
     "labels": {"approve": "Submit for Underwriting"}},
    {"id": "credit_risk", "role": "credit_risk", "label": "Credit Underwriting", "short": "Underwriting",
     "sla_hours": 72, "labels": {"approve": "Recommend for Sanction", "send_back": "Return to RM",
                                 "reject": "Decline"}},
]
ROLES = {"rm": "Relationship Manager", "credit_risk": "Credit Underwriter"}


def _topics():
    return hg.topics(STAGES, ROLES)


def test_help_questions_are_recognised():
    for q in ["How do I start a new proposal?", "Why can’t I submit?", "What does DSCR mean?",
              "Where is the audit trail report?", "I am stuck", "how do i switch role", "Can I delete this?"]:
        assert hg.is_help_question(q), q


def test_record_questions_are_not_taken_as_help():
    for q in ["What is the DSCR?", "Summarise the borrower", "What are the key risks?", "What is still missing?",
              "What security is offered?", "How much is requested?"]:
        assert not hg.is_help_question(q), q


def test_search_finds_the_right_topic():
    t = _topics()
    assert hg.search("How do I start a new proposal?", t, "rm", "list")[0]["id"] == "initiate"
    assert hg.search("where are the reports", t, "rm", "case")[0]["id"] == "reports"
    assert hg.search("What does DSCR mean?", t, "rm", "case")[0]["id"] == "term_dscr"
    assert hg.search("how do I add a mitigant to a deviation", t, "credit_risk", "case")[0]["id"] == "deviations"


def test_stage_topics_use_the_configured_button_labels():
    t = {x["id"]: x for x in _topics()}
    assert "Recommend for Sanction" in t["stage_credit_risk"]["text"]
    assert "Return to RM" in t["stage_credit_risk"]["text"]


def test_glossary_is_read_from_the_user_guide():
    ids = {x["id"] for x in hg.glossary()}
    assert {"term_cam", "term_dscr", "term_mitigant"} <= ids


def test_offline_answer_without_llm():
    out = hg.answer("How do I generate the CAM?", {"role": "rm", "proposal": {"status": "open"}}, _topics())
    assert out["mode"] == "guide"
    assert "Generate CAM (AI)" in out["answer"]
    assert out["goto"]["target"] == "sec-cam"


def test_blocked_answer_lists_live_blockers():
    ctx = {"role": "rm", "proposal": {"status": "open", "with_you": True, "main_action": "Submit for Underwriting",
                                      "blocking": ["Mandatory fields pending: PAN"], "needs_justification": []}}
    out = hg.answer("Why can’t I submit?", ctx, _topics())
    assert "Mandatory fields pending: PAN" in out["answer"]
    assert "Submit for Underwriting" in out["answer"]


def test_blocked_answer_when_proposal_is_with_someone_else():
    ctx = {"role": "rm", "proposal": {"status": "open", "with_you": False, "stage": "Credit Underwriting",
                                      "held_by": "Rahul Mehta (Credit Underwriter)"}}
    out = hg.answer("why is the button disabled", ctx, _topics())
    assert "Rahul Mehta" in out["answer"] and "only they can move it on" in out["answer"]


def test_unknown_question_says_so():
    out = hg.answer("What is the weather in Mumbai?", {"role": "rm"}, _topics())
    assert "does not cover" in out["answer"]


class _FakeLLM:
    name, model = "fake", "fake-model"

    def __init__(self, reply):
        self.reply = reply

    def generate(self, **_):
        return self.reply


def test_ai_answer_is_used_when_grounded():
    llm = _FakeLLM('{"answer": "Click **Initiate Proposal** in **My Work Queue**.", "topics_used": ["initiate"]}')
    out = hg.answer("How do I start a proposal?", {"role": "rm"}, _topics(), llm)
    assert out["mode"] == "ai" and "Initiate Proposal" in out["answer"]


def test_ai_answer_with_an_invented_figure_falls_back_to_the_guide():
    llm = _FakeLLM('{"answer": "You can lend up to ₹987654 Cr.", "topics_used": []}')
    out = hg.answer("How do I start a proposal?", {"role": "rm"}, _topics(), llm)
    assert out["mode"] == "guide" and "987654" not in out["answer"]


def test_a_pending_data_source_is_explained_with_the_fix():
    ctx = {"role": "rm", "proposal": {"status": "open", "with_you": True, "main_action": "Submit for Underwriting",
                                      "blocking": ["Required data sources pending: Regulatory lists: wilful defaulter, "
                                                   "RBI defaulter, CFMC fraud, suits & NCLT — upload in Documents & "
                                                   "CAM → Data Sources"]}}
    out = hg.answer("Why can’t I submit?", ctx, _topics())
    assert "Regulatory lists" in out["answer"] and "**Upload**" in out["answer"]
    assert out["goto"]["target"] == "sec-src"


# ── "what is still missing?" and AI errors kept out of the chat ─────────────────────────────────────────────

def test_what_is_missing_questions_are_recognised():
    from src.flow.service import _MISSING
    for q in ["What is still missing?", "what's pending", "Is anything missing?", "what else do we need",
              "What remains?"]:
        assert _MISSING.search(q), q
    for q in ["Summarise the borrower", "What is the DSCR?", "Why can’t I submit?"]:
        assert not _MISSING.search(q), q


class _BrokenLLM:
    name, model = "vertex_ai_gemini", "gemini"

    def generate(self, **_):
        raise RuntimeError("Your default credentials were not found. See https://cloud.google.com/docs/...")


def test_an_unreachable_model_is_not_shown_to_the_officer():
    from src.flow import copilot as cp
    out = cp.ask("summarise the borrower", {"borrower": "Infosys Limited"}, _BrokenLLM())
    assert "credentials" not in out["note"] and "https://" not in out["note"]
    assert out["note"].startswith("AI answers are unavailable")
    assert out["ai_failed"] == "unavailable" and "credentials" in out["ai_error"]


def test_an_answer_failing_the_figures_check_is_still_reported_as_rejected():
    from src.flow import copilot as cp
    out = cp.ask("what is the dscr", {"borrower": "Infosys Limited", "dscr": "1.40"},
                 _FakeLLM('{"answer": "DSCR is 9.99x", "fields_used": ["dscr"]}'))
    assert out["ai_failed"] == "rejected" and "was rejected" in out["note"]


def test_record_answers_without_ai_read_as_sentences():
    from src.flow import copilot as cp
    rec = cp.clean({"borrower": "ABC Engineering",
                    "mandatory_checks": [{"check": "Group exposure", "result": "Open", "detail": "Over the limit"}]})
    text = cp.lookup_answer("group exposure detail", rec)["answer"]
    assert "**Group exposure** (mandatory check) · Open — detail: Over the limit" in text
    assert "[0]" not in text and "mandatory checks[" not in text
    assert "couldn’t find" in cp.lookup_answer("weather in mumbai", rec)["answer"]


# ── "Ask Copilot" on an action-bar blocker ─────────────────────────────────────────────────────────────────

LIVE = ["Required data sources pending: MCA company master, directors & charges, Audited financial statements — upload "
        "in Documents & CAM → Data Sources", "Generate or ingest the CAM", "Mandatory fields pending: PAN, GSTIN"]


def test_each_short_blocker_is_matched_to_its_kind():
    assert hg.blocker_kind("7 required documents still needed") == "sources"
    assert hg.blocker_kind("The CAM has not been generated yet") == "cam_missing"
    assert hg.blocker_kind("2 mandatory fields still missing") == "fields"
    assert hg.blocker_kind("3 policy deviation(s) need a mitigant and justification") == "deviations"
    assert hg.blocker_kind("1 condition(s) precedent open") == "conditions"


def test_a_blocker_is_explained_with_the_live_detail_why_and_how():
    out = hg.explain_blocker("How do I clear this: 2 required documents still needed", LIVE, _topics())
    assert "MCA company master, directors & charges, Audited financial statements" in out["answer"]
    assert "**Why:**" in out["answer"] and "**How to clear it:**" in out["answer"]
    assert out["goto"]["target"] == "sec-src"
    assert hg.explain_blocker("How do I clear this: 2 mandatory fields still missing", LIVE,
                              _topics())["goto"]["target"] == "missing"


def test_a_blocker_already_cleared_says_so():
    out = hg.explain_blocker("How do I clear this: The CAM is out of date", LIVE, _topics())
    assert "no longer holding" in out["answer"]


# ── documents dropped at once are sorted to their source ────────────────────────────────────────────────────

def test_documents_are_sorted_by_content_and_unclear_ones_are_left():
    from src.flow.acquire.classify import classify
    assert classify("doc.pdf", "Statement of Account. Opening balance 1,000. Closing balance 2,000. IFSC") == "bank_statements"
    assert classify("doc.pdf", "GSTR-3B summary. Taxable value. IGST CGST SGST") == "gst"
    assert classify("doc.pdf", "Annual Report 2025. Independent Auditor's Report. Statement of Profit and Loss") == "financials"
    assert classify("doc.pdf", "Wilful defaulter: No. CFMC fraud registry: No. NCLT: None") == "registries"
    assert classify("cibil_report.pdf", "") == "bureau"
    assert classify("doc.pdf", "Minutes of the board meeting held on Tuesday") is None
