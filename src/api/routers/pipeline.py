"""Internal API for the ADK credit-pipeline agent: run one CAM pipeline step of an open run.

Not for browsers: every call needs the shared service token (``X-Pipeline-Token`` equal to the
``PIPELINE_SERVICE_TOKEN`` environment variable). Without that variable set, the API is switched off.
The handler is a plain ``def`` so FastAPI runs it in its thread pool: steps of independent branches,
called at the same time by the agent, run side by side as in the in-process pipeline.
"""

import hmac
import os
from typing import Optional

from fastapi import APIRouter, Header, HTTPException

from src.application.case_service import CASE_STEPS
from src.application.pipeline_runs import RUNS, RunNotFound

router = APIRouter(prefix="/api/pipeline", tags=["pipeline (internal)"])


def _authorised(token: Optional[str]) -> None:
    expected = os.getenv("PIPELINE_SERVICE_TOKEN") or ""
    if not expected:
        raise HTTPException(status_code=503, detail="Pipeline API is switched off (no service token configured)")
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Invalid pipeline service token")


@router.get("/runs/{run_id}")
def run_info(run_id: str, x_pipeline_token: Optional[str] = Header(None)):
    """The run's steps, in pipeline order, with each one's dependencies (for the agent's checks)."""
    _authorised(x_pipeline_token)
    try:
        run = RUNS.get(run_id)
    except RunNotFound:
        raise HTTPException(status_code=404, detail=f"Pipeline run {run_id} not found") from None
    return {"run_id": run_id, "failure": run.failure, "finished": sorted(run.finished),
            "steps": [{"name": a.name, "requires": list(a.requires), "waits_for": list(a.waits_for),
                       "critical": a.critical} for a in run.pipeline.agents]
            # the case analysis after the pipeline: its first steps need the finished pipeline (narrative)
            + [{"name": name, "requires": list(needs) or [run.pipeline.agents[-1].name], "waits_for": [],
                "critical": True} for name, _, _, needs in CASE_STEPS]}


@router.post("/runs/{run_id}/steps/{step}")
def run_step(run_id: str, step: str, x_pipeline_token: Optional[str] = Header(None)):
    """Run one step; returns its status. 404 for an unknown run or step."""
    _authorised(x_pipeline_token)
    try:
        run = RUNS.get(run_id)
        return run.run_step(step)
    except RunNotFound:
        raise HTTPException(status_code=404, detail=f"Pipeline run {run_id} not found") from None
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e).strip("'\"")) from None
