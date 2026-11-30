"""The workflow against a stand-in LOS (no network, no model): order, parallelism, failure handling."""

import asyncio
import json
import time

import pytest
from google.adk.apps import App
from google.adk.runners import InMemoryRunner
from google.genai import types

from app import agent, los

STEP_SECONDS = 0.2


class FakeLos:
    """Records when each step starts and ends; each step 'works' for STEP_SECONDS."""

    def __init__(self, fail=None, critical=True, plan=None):
        self.spans: dict[str, tuple[float, float]] = {}
        self.fail, self.critical = fail, critical
        self.plan = plan or agent.PLAN

    async def run_info(self, run_id):
        return {
            "steps": [
                {"name": k, "requires": v["requires"], "waits_for": v["waits_for"]}
                for k, v in self.plan.items()
            ]
        }

    async def run_step(self, run_id, step):
        start = time.perf_counter()
        await asyncio.sleep(STEP_SECONDS)
        self.spans[step] = (start, time.perf_counter())
        if step == self.fail:
            return {
                "step": step,
                "status": "failed",
                "critical": self.critical,
                "error": "boom",
            }
        return {"step": step, "status": "completed", "critical": True}


def run_workflow(fake, monkeypatch):
    monkeypatch.setattr(los, "run_info", fake.run_info)
    monkeypatch.setattr(los, "run_step", fake.run_step)

    async def go():
        runner = InMemoryRunner(app=App(name="app", root_agent=agent.root_agent))
        session = await runner.session_service.create_session(
            app_name="app", user_id="u"
        )
        msg = types.Content(
            role="user",
            parts=[types.Part(text=json.dumps({"run_id": "R1", "entity_id": "E1"}))],
        )
        events = []
        async for ev in runner.run_async(
            user_id="u", session_id=session.id, new_message=msg
        ):
            events.append(ev)
        return events

    return asyncio.run(go())


def test_every_step_runs_after_its_dependencies(monkeypatch):
    fake = FakeLos()
    run_workflow(fake, monkeypatch)
    assert set(fake.spans) == set(agent.PLAN)
    for step, deps in agent.PLAN.items():
        for dep in deps["requires"] + deps["waits_for"]:
            assert fake.spans[dep][1] <= fake.spans[step][0], (
                f"{step} started before {dep} ended"
            )


def test_independent_steps_run_side_by_side(monkeypatch):
    fake = FakeLos()
    start = time.perf_counter()
    run_workflow(fake, monkeypatch)
    elapsed = time.perf_counter() - start

    def overlap(a, b):
        return (
            fake.spans[a][0] < fake.spans[b][1] and fake.spans[b][0] < fake.spans[a][1]
        )

    assert overlap("data_ingestion", "pep_screening")
    assert overlap("financial_analysis", "validation")
    assert overlap("financial_analysis", "notes_reader")
    assert overlap("observations", "stress_test")
    assert overlap("investigation", "repayment")
    # critical path: ingestion → financial → benchmark → policy → narrative → observations →
    # investigation → challenge → reassessment → final_cam = 10 steps, not 15 one after another
    assert elapsed < 12.5 * STEP_SECONDS


def test_a_critical_failure_stops_the_run(monkeypatch):
    fake = FakeLos(fail="financial_analysis", critical=True)
    with pytest.raises(Exception, match="boom"):
        run_workflow(fake, monkeypatch)
    assert "policy" not in fake.spans and "narrative" not in fake.spans


def test_a_non_critical_failure_does_not(monkeypatch):
    fake = FakeLos(fail="pep_screening", critical=False)
    run_workflow(fake, monkeypatch)
    assert "narrative" in fake.spans


def test_a_changed_los_pipeline_is_refused(monkeypatch):
    plan = {**agent.PLAN, "pricing": {"requires": ["policy"], "waits_for": []}}
    fake = FakeLos(plan=plan)
    with pytest.raises(Exception, match="differs from this workflow"):
        run_workflow(fake, monkeypatch)
    assert fake.spans == {}
