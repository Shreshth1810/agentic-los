"""The bell's updates: a CAM that finished (or stopped) while the officer was elsewhere is listed for them."""

from datetime import datetime
from types import SimpleNamespace

from src.flow.service import FlowService

NOW = datetime(2026, 12, 3, 12, 0, 0)
STAGES = {"rm": {"id": "rm", "role": "rm"}, "credit_risk": {"id": "credit_risk", "role": "credit_underwriter"}}


def _svc(*cases):
    stub = SimpleNamespace(store=SimpleNamespace(all=lambda: list(cases)), stage=lambda sid: STAGES[sid], now=lambda: NOW)
    return lambda role: FlowService._updates(stub, role)


def _case(cid="C1", stage="rm", status="open", **cam):
    return {"case_id": cid, "borrower_name": "Acme Ltd", "stage": stage, "status": status, "decisions": [],
            "queries": [], "cam": {"mode": "generate", **cam}}


def test_cam_ready_is_listed_for_the_officer_holding_the_proposal():
    updates = _svc(_case(state="ready", generated_at="2026-12-03T11:58:00"))
    [u] = updates("rm")
    assert u["kind"] == "cam_ready" and u["case_id"] == "C1" and u["at"] == "2026-12-03T11:58:00"
    assert updates("credit_underwriter") == []                   # not their stage


def test_cam_stopped_is_listed_with_its_time():
    [u] = _svc(_case(state="failed", failed_at="2026-12-03T11:00:00"))("rm")
    assert u["kind"] == "cam_failed" and "resume" in u["text"]


def test_no_cam_update_when_closed_old_running_or_ingested():
    assert _svc(_case(status="disbursed", state="ready", generated_at="2026-12-03T11:58:00"))("rm") == []
    assert _svc(_case(state="ready", generated_at="2026-11-01T10:00:00"))("rm") == []      # older than 14 days
    assert _svc(_case(state="running"))("rm") == []
    assert _svc(_case(state="failed"))("rm") == []                                        # failed before failed_at existed
    ingested = _case(state="ready", generated_at="2026-12-03T11:58:00"); ingested["cam"]["mode"] = "upload"
    assert _svc(ingested)("rm") == []
