"""CAM pipeline runs driven step by step from outside the LOS (the ADK credit-pipeline agent).

The LOS prepares a run (borrower, verified overrides, live news) and keeps its working context here;
the agent on Agent Runtime decides the order and calls ``run_step`` once per pipeline agent. Each step
runs the existing agent on the same context, exactly as ``src/agentic/graph.py`` does in-process:

  * a required predecessor without a result fails the step ("Missing results from required agent(s)");
  * the step's log entry and progress events are recorded by ``SuperAgent._record`` (same progress bar);
  * a completed step's data goes to ``context["results"][name]``;
  * a failed *critical* step marks the run failed; later steps are refused.

Steps of independent branches may run at the same time (the agent fans out), as in the parallel graph.

After the pipeline, the case analysis (observations, investigation, challenge, repayment, stress test,
reassessment, banker CAM: ``case_service.CASE_STEPS``) runs the same way, one call per step, on the case built
from the finished pipeline; ``case`` then holds the complete case record, as ``build_case_result`` builds it.
Runs live in memory (the LOS runs as one instance) and are dropped after ``TTL_SECONDS`` without use.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional
from uuid import uuid4

from src.agents.base_agent import AgentResult

TTL_SECONDS = 30 * 60


def _case_steps():
    from src.application.case_service import CASE_STEPS
    return CASE_STEPS


class RunNotFound(KeyError):
    pass


@dataclass
class PipelineRun:
    run_id: str
    pipeline: Any                              # SuperAgent: its agents and its _record
    context: dict
    emit: Optional[Callable[[dict], None]]
    entries: dict[int, dict] = field(default_factory=dict)
    finished: set[str] = field(default_factory=set)
    failure: Optional[str] = None              # a critical step failed: the run stops
    started: int = 0                           # steps the agent started
    entity_id: str = ""
    case: Optional[dict] = None                # the case record, once the pipeline finished (case steps)
    case_done: set[str] = field(default_factory=set)
    touched: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def steps(self) -> list[str]:
        return [a.name for a in self.pipeline.agents] + [c[0] for c in _case_steps()]

    def run_step(self, name: str) -> dict:
        """Run one pipeline agent (or, after the pipeline, one case-analysis step); returns its outcome."""
        if name in {c[0] for c in _case_steps()}:
            return self._run_case_step(name)
        agents = {a.name: (i, a) for i, a in enumerate(self.pipeline.agents, start=1)}
        if name not in agents:
            raise KeyError(f"Unknown pipeline step '{name}'")
        step, agent = agents[name]
        with self.lock:
            self.touched = time.monotonic()
            if self.failure:
                return {"step": name, "status": "refused", "critical": agent.critical,
                        "error": f"Run stopped: {self.failure}"}
            if name in self.finished:            # a retried call: report the first outcome
                e = self.entries.get(step) or {}
                return {"step": name, "status": e.get("status"), "critical": agent.critical,
                        "error": e.get("error"), "duration_ms": e.get("duration_ms"), "repeat": True}
            self.started += 1
            missing = [d for d in agent.requires if d not in self.context["results"]]
        if self.emit:
            self.emit({"type": "agent_start", "agent": agent.name, "description": agent.description,
                       "step": step, "total": len(agents), "lane": "llm" if agent.uses_llm else "deterministic"})
        if missing:
            result = AgentResult(
                agent_name=name, status="failed",
                error=f"Missing results from required agent(s): {', '.join(missing)}",
                diagnostics={"execution_mode": "skipped", "llm_invoked": False, "llm_calls": 0,
                             "output_present": False, "skip_reason": "missing requirements"})
        else:
            result = agent.execute(self.context)     # outside the lock: independent steps run side by side
        with self.lock:
            self.touched = time.monotonic()
            self.finished.add(name)
            self.pipeline._record(step, agent, result, self.emit, self.entries)
            if result.status == "completed" and result.data:
                self.context["results"][name] = result.data
            elif result.status == "failed" and agent.critical:
                self.failure = f"Critical agent '{name}' failed: {result.error}"
        return {"step": name, "status": result.status, "critical": agent.critical, "error": result.error,
                "duration_ms": result.duration_ms}

    def _run_case_step(self, name: str) -> dict:
        from src.application.case_service import build_case_base

        step, key, fn, needs = next(c for c in _case_steps() if c[0] == name)
        clock = time.perf_counter()
        with self.lock:
            self.touched = time.monotonic()
            if self.failure:
                return {"step": name, "status": "refused", "critical": True, "error": f"Run stopped: {self.failure}"}
            if name in self.case_done:
                return {"step": name, "status": "completed", "critical": True, "error": None, "repeat": True}
            pending = [a.name for a in self.pipeline.agents if a.name not in self.finished]
            missing = [d for d in needs if d not in self.case_done]
            if pending or missing:
                return {"step": name, "status": "refused", "critical": True,
                        "error": f"'{name}' needs {', '.join(pending + missing)} first"}
            if self.case is None:
                self.case = build_case_base(self.entity_id, self.context["company_data"], self.context, [])
            snapshot = dict(self.case)
        try:
            value = fn(snapshot, self.context["company_data"])   # outside the lock: independent steps side by side
        except Exception as e:                    # as in the built-in path, a failure here fails the run
            with self.lock:
                self.failure = f"Case step '{name}' failed: {e}"
            return {"step": name, "status": "failed", "critical": True, "error": str(e)}
        with self.lock:
            self.case[key] = value
            self.case_done.add(name)
        return {"step": name, "status": "completed", "critical": True, "error": None,
                "duration_ms": round((time.perf_counter() - clock) * 1000, 3)}

    def log(self) -> list[dict]:
        return [self.entries[i] for i in sorted(self.entries)]

    def missing_steps(self) -> list[str]:
        return [s for s in self.steps if s not in self.finished and s not in self.case_done]


class PipelineRuns:
    """The runs in progress, by id (thread-safe)."""

    def __init__(self) -> None:
        self._runs: dict[str, PipelineRun] = {}
        self._lock = threading.Lock()

    def open(self, pipeline, company_data: dict, on_progress=None, stores=None, entity_id: str = "") -> PipelineRun:
        from src.application import agent_writer
        agent_writer.attach(pipeline)             # the notes reader and the narrative write via the agent
        context: dict = {"company_data": company_data, "results": {}}
        emit = pipeline._serialized(on_progress)
        if emit:
            context["_on_progress"] = emit
        if stores:
            context["_stores"] = stores
        run = PipelineRun(run_id=uuid4().hex, pipeline=pipeline, context=context, emit=emit, entity_id=entity_id)
        with self._lock:
            self._expire()
            self._runs[run.run_id] = run
        return run

    def get(self, run_id: str) -> PipelineRun:
        with self._lock:
            self._expire()
            run = self._runs.get(run_id)
        if run is None:
            raise RunNotFound(run_id)
        return run

    def close(self, run_id: str) -> None:
        with self._lock:
            self._runs.pop(run_id, None)

    def _expire(self) -> None:
        now = time.monotonic()
        for rid in [r for r, run in self._runs.items() if now - run.touched > TTL_SECONDS]:
            self._runs.pop(rid, None)


RUNS = PipelineRuns()
