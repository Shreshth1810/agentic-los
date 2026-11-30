"""The read-only record endpoint the ADK Credit Copilot (credit-copilot/) answers from: the same
record and 'asked_by' block the built-in copilot gives its model, and the built-in copilot still
answers from it."""

from fastapi.testclient import TestClient

from src.application.container import build_container

E = "DLFR001"


def test_the_agent_reads_the_same_record_the_builtin_copilot_answers_from():
    svc = build_container().flow
    rm = svc.sign_in("f_rm")
    case = svc.create(rm, entity_id=E)
    try:
        cid = case["case_id"]
        rec = svc.copilot_record(cid, rm)
        assert rec["borrower"] == case["borrower_name"]
        assert rec["asked_by"]["role"] == "Relationship Manager"
        assert rec["asked_by"]["proposal_is_with_them"] == "yes"   # formatted as people read it
        assert rec["facility_requested"]["amount_cr"] == "₹500 Cr"      # formatted, empty fields dropped

        seen = {}

        def ask(question, record, llm, system_prompt=None):
            seen["record"] = record
            return {"answer": "From the record.", "mode": "ai"}

        from src.flow import copilot as cp

        real, cp.ask = cp.ask, ask
        try:
            svc.chat(cid, rm, "What are the key risks?")
        finally:
            cp.ask = real
        assert seen["record"] == rec                         # one record, both copilots
    finally:
        svc.delete_cases([case["case_id"]], rm)


def test_the_record_endpoint_needs_a_session():
    from src.api.main import app

    client = TestClient(app)
    assert client.get("/api/flow/cases/X/record").status_code in (401, 403)
