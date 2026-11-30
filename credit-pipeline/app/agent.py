# ruff: noqa
# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Credit Pipeline: the LOS's CAM pipeline as an ADK graph workflow (spec: .agents-cli-spec.md).

The workflow runs the eight pipeline steps, each as one call to the LOS
(``POST /api/pipeline/runs/{run_id}/steps/{step}``), in the same order and with the same parallel
branches as the in-process graph (src/agents/pipeline.py), then the case analysis after it
(src/application/case_service.py CASE_STEPS):

    data_ingestion ─┬─ financial_analysis ── benchmark ─┐
                    ├─ validation ──────────────────────┴─ policy ─┐
                    └─ notes_reader ───────────────────────────────┤
    pep_screening ─────────────────────────────────────────────────┴─ narrative ─┐
                                                                                 │
      ┌─ observations ─┬─ investigation ── challenge ─┐                         │
      │                └─ repayment ──────────────────┤                         │
      └─ stress_test ─────────────────────────────────┴─ reassessment ── final_cam

The LOS keeps the run's working data and does the engine work (rules and arithmetic stay deterministic
code); this agent decides the order, runs independent steps side by side, and stops the run when a
critical step fails. The two steps that use a model (notes_reader, narrative) send their model work back
to this agent's writer (app/writer.py), an LlmAgent with the task's skill.
"""

from typing import Any

from google.adk.apps import App
from google.adk.events.event import Event
from google.adk.workflow import JoinNode, Workflow
from pydantic import BaseModel

from app import los

# The steps and their dependencies, as the in-process pipeline declares them (agent.requires /
# agent.waits_for). check_plan compares this with the LOS at the start of every run, so a pipeline
# changed in the LOS but not here fails loudly instead of running in the wrong order.
PLAN: dict[str, dict[str, Any]] = {
    "data_ingestion": {"requires": [], "waits_for": []},
    "pep_screening": {"requires": [], "waits_for": []},
    "financial_analysis": {"requires": ["data_ingestion"], "waits_for": []},
    "validation": {"requires": ["data_ingestion"], "waits_for": []},
    "benchmark": {"requires": ["financial_analysis"], "waits_for": []},
    "policy": {
        "requires": ["financial_analysis", "validation", "benchmark"],
        "waits_for": [],
    },
    "notes_reader": {"requires": ["data_ingestion"], "waits_for": []},
    "narrative": {
        "requires": ["financial_analysis", "validation", "benchmark", "policy"],
        "waits_for": ["pep_screening", "notes_reader"],
    },
    # the case analysis after the pipeline
    "observations": {"requires": ["narrative"], "waits_for": []},
    "investigation": {"requires": ["observations"], "waits_for": []},
    "challenge": {"requires": ["observations", "investigation"], "waits_for": []},
    "repayment": {"requires": ["observations"], "waits_for": []},
    "stress_test": {"requires": ["narrative"], "waits_for": []},
    "reassessment": {
        "requires": ["investigation", "challenge", "repayment", "stress_test"],
        "waits_for": [],
    },
    "final_cam": {"requires": ["reassessment"], "waits_for": []},
}


class RunRequest(BaseModel):
    """What the LOS sends to start: the run it opened, and the borrower (for traces)."""

    run_id: str
    entity_id: str = ""


async def check_plan(node_input: RunRequest) -> Event:
    """Confirm the LOS's pipeline matches this workflow, then start."""
    info = await los.run_info(node_input.run_id)
    theirs = {
        s["name"]: {
            "requires": sorted(s["requires"]),
            "waits_for": sorted(s["waits_for"]),
        }
        for s in info["steps"]
    }
    ours = {
        k: {"requires": sorted(v["requires"]), "waits_for": sorted(v["waits_for"])}
        for k, v in PLAN.items()
    }
    if theirs != ours:
        raise los.StepError(
            "The LOS pipeline differs from this workflow; update PLAN in app/agent.py. "
            f"LOS: {theirs}"
        )
    # Event(state=...) is ADK's documented shortcut for actions.state_delta (the step nodes read run_id
    # from it; tests/unit/test_workflow.py proves it); ty only sees the pydantic fields.
    return Event(  # ty: ignore[pydantic-discarded-extra-argument]
        output={"run_id": node_input.run_id},
        state={"run_id": node_input.run_id, "entity_id": node_input.entity_id},
    )


async def _step(name: str, run_id: str) -> dict:
    """Run one step in the LOS. A failed critical step (or a refused one) stops the workflow."""
    out = await los.run_step(run_id, name)
    status = out.get("status")
    if status == "refused" or (status == "failed" and out.get("critical")):
        raise los.StepError(out.get("error") or f"{name} failed")
    return out


# One function node per pipeline step; ``run_id`` comes from the workflow state.
async def data_ingestion(run_id: str) -> dict:
    return await _step("data_ingestion", run_id)


async def pep_screening(run_id: str) -> dict:
    return await _step("pep_screening", run_id)


async def financial_analysis(run_id: str) -> dict:
    return await _step("financial_analysis", run_id)


async def validation(run_id: str) -> dict:
    return await _step("validation", run_id)


async def benchmark(run_id: str) -> dict:
    return await _step("benchmark", run_id)


async def policy(run_id: str) -> dict:
    return await _step("policy", run_id)


async def notes_reader(run_id: str) -> dict:
    return await _step("notes_reader", run_id)


async def narrative(run_id: str) -> dict:
    return await _step("narrative", run_id)


# The case analysis: code nodes (rules and arithmetic in the LOS, no model).
async def observations(run_id: str) -> dict:
    return await _step("observations", run_id)


async def investigation(run_id: str) -> dict:
    return await _step("investigation", run_id)


async def challenge(run_id: str) -> dict:
    return await _step("challenge", run_id)


async def repayment(run_id: str) -> dict:
    return await _step("repayment", run_id)


async def stress_test(run_id: str) -> dict:
    return await _step("stress_test", run_id)


async def reassessment(run_id: str) -> dict:
    return await _step("reassessment", run_id)


async def final_cam(run_id: str) -> dict:
    return await _step("final_cam", run_id)


def done(node_input: dict) -> Event:
    """The run is complete; the LOS saves the case."""
    return Event(output={"status": "completed", "final_cam": node_input})


before_policy = JoinNode(name="before_policy")  # validation + benchmark
before_narrative = JoinNode(name="before_narrative")  # policy + screening + notes
before_reassessment = JoinNode(
    name="before_reassessment"
)  # challenge + repayment + stress

root_agent = Workflow(
    # Keep in sync with create_params.root_agent_name in agents-cli-manifest.yaml:
    # telemetry reports this name as gen_ai.agent.name, and agents-cli reports the
    # manifest's value. Renaming the agent only here makes the two disagree, and
    # anything selecting traces by name stops finding this agent's.
    name="credit_pipeline",
    description="Runs the LOS's CAM pipeline and case analysis in dependency order, in parallel where independent.",
    input_schema=RunRequest,
    edges=[
        ("START", check_plan),
        (check_plan, (data_ingestion, pep_screening)),
        (data_ingestion, (financial_analysis, validation, notes_reader)),
        (financial_analysis, benchmark),
        ((validation, benchmark), before_policy),
        (before_policy, policy),
        ((policy, pep_screening, notes_reader), before_narrative),
        (before_narrative, narrative),
        (narrative, (observations, stress_test)),
        (observations, (investigation, repayment)),
        (investigation, challenge),
        ((challenge, repayment, stress_test), before_reassessment),
        (before_reassessment, reassessment),
        (reassessment, final_cam),
        (final_cam, done),
    ],
)

app = App(
    root_agent=root_agent,
    name="app",
)
