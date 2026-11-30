"""Starting the ADK credit-pipeline agent (credit-pipeline/) for one CAM run.

``PIPELINE_BACKEND`` chooses who orchestrates the CAM pipeline:

  builtin (default)  the in-process graph runner (src/agents/pipeline.py), as before
  adk                the credit-pipeline agent: the LOS opens a run (src/application/pipeline_runs.py), the
                     agent calls back POST /api/pipeline/runs/{run_id}/steps/{step} for each step

Where the agent is (``adk`` only):

  PIPELINE_AGENT_URL       the agent's ADK server (local: ``agents-cli playground`` / ``agents-cli run
                           --start-server``; or a Cloud Run deployment): POST /apps/app/users/{u}/sessions,
                           then POST /run
  PIPELINE_AGENT_RESOURCE  an Agent Runtime deployment (projects/…/locations/…/reasoningEngines/…): the same
                           routes through Agent Runtime's /api passthrough, with the LOS's Google credentials

The agent calls the LOS back at the URL it is configured with (its own LOS_BASE_URL), with the shared
service token ``PIPELINE_SERVICE_TOKEN``.
"""

from __future__ import annotations

import json
import logging
import os

import httpx

log = logging.getLogger(__name__)

APP_NAME = "app"
TIMEOUT_SECONDS = float(os.getenv("PIPELINE_AGENT_TIMEOUT_SECONDS", "1200"))   # above the LOS's 900 s


_CLIENT: httpx.Client | None = None


def _client() -> httpx.Client:
    """One pooled client for the process: creating an httpx client loads the CA bundle (~150 ms on
    Windows), and keep-alive saves a connection per call."""
    global _CLIENT
    if _CLIENT is None or _CLIENT.is_closed:
        _CLIENT = httpx.Client(timeout=httpx.Timeout(TIMEOUT_SECONDS, connect=10.0))
    return _CLIENT


class AgentUnavailable(RuntimeError):
    """The agent could not be reached or did not accept the run (nothing was run)."""


class AgentFailed(RuntimeError):
    """The agent accepted the run but did not finish it."""


def backend() -> str:
    return (os.getenv("PIPELINE_BACKEND") or "builtin").strip().lower()


def drive(pipeline, entity_id: str, company: dict, on_progress=None, stores=None) -> dict | None:
    """Run the CAM pipeline with the agent driving the steps (PIPELINE_BACKEND=adk).

    Returns the pipeline context, as ``SuperAgent.execute_pipeline`` does, with ``pipeline.pipeline_log``
    set. Returns None when the agent could not be reached and no step ran, so the caller runs the
    built-in pipeline instead. A critical step failing raises the same error the built-in pipeline raises.
    """
    import time

    from src.application.pipeline_runs import RUNS

    run_ = RUNS.open(pipeline, company, on_progress=on_progress, stores=stores, entity_id=entity_id)
    clock = time.perf_counter()
    try:
        try:
            run(run_.run_id, entity_id)
        except AgentUnavailable as e:
            if run_.started == 0:
                log.warning("[PIPELINE] %s; running the built-in pipeline instead", e)
                return None
            raise
        except AgentFailed:
            if run_.failure:                     # the agent stopped because a critical step failed
                raise RuntimeError(run_.failure) from None
            raise
        if run_.failure:
            raise RuntimeError(run_.failure)
        if run_.missing_steps():
            raise RuntimeError("credit-pipeline agent finished without running: " + ", ".join(run_.missing_steps()))
        log.info("[PIPELINE] %s: %d steps via the credit-pipeline agent in %.1fs", entity_id,
                 len(run_.finished) + len(run_.case_done), time.perf_counter() - clock)
        if run_.case is not None:                # the case analysis ran as agent steps too
            run_.context["_case"] = run_.case
        return run_.context
    finally:
        pipeline.pipeline_log = run_.log()
        RUNS.close(run_.run_id)


_CREDENTIALS = None


def _target(resource_env: str = "PIPELINE_AGENT_RESOURCE", url_env: str = "PIPELINE_AGENT_URL") -> tuple[str, dict]:
    """An agent's base URL and auth headers (the pipeline agent by default; the copilot passes its own
    settings' names).

    Agent Runtime serves the container's own HTTP routes under an ``/api`` passthrough
    (``https://{location}-aiplatform.googleapis.com/reasoningEngines/v1/{resource}/api/...``), called with
    the LOS's Google credentials (its service account on Cloud Run, ADC on a laptop). A plain server
    (local or Cloud Run) is called at PIPELINE_AGENT_URL without them.
    """
    global _CREDENTIALS
    resource = (os.getenv(resource_env) or "").strip().strip("/")
    if resource:
        parts = resource.split("/")
        if len(parts) < 6 or parts[0] != "projects" or parts[2] != "locations":
            raise ValueError(f"{resource_env} is not projects/…/locations/…/reasoningEngines/…: {resource}")
        if _CREDENTIALS is None:
            import google.auth
            _CREDENTIALS, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        if not _CREDENTIALS.valid:
            import google.auth.transport.requests
            _CREDENTIALS.refresh(google.auth.transport.requests.Request())
        url = f"https://{parts[3]}-aiplatform.googleapis.com/reasoningEngines/v1/{resource}/api"
        return url, {"Authorization": f"Bearer {_CREDENTIALS.token}"}
    url = (os.getenv(url_env) or "").rstrip("/")
    if not url:
        raise ValueError(f"Neither {resource_env} nor {url_env} is set")
    return url, {}


def run(run_id: str, entity_id: str) -> None:
    """Have the agent drive run ``run_id`` to the end. Returns when the agent finished."""
    try:
        url, headers = _target()
    except Exception as e:
        raise AgentUnavailable(str(e)) from e
    user = f"los-{entity_id}"
    message = {"role": "user", "parts": [{"text": json.dumps({"run_id": run_id, "entity_id": entity_id})}]}
    http = _client()
    try:
        s = http.post(f"{url}/apps/{APP_NAME}/users/{user}/sessions", json={}, headers=headers)
        s.raise_for_status()
        session_id = s.json()["id"]
    except Exception as e:                       # nothing ran yet: the caller may fall back
        raise AgentUnavailable(f"credit-pipeline agent not reachable at {url}: {e}") from e
    try:
        r = http.post(f"{url}/run", headers=headers,
                      json={"app_name": APP_NAME, "user_id": user, "session_id": session_id,
                            "new_message": message})
    except Exception as e:
        raise AgentFailed(f"credit-pipeline agent call failed: {e}") from e
    if r.status_code >= 400:
        raise AgentFailed(f"credit-pipeline agent returned HTTP {r.status_code}: {r.text[:300]}")
    events = r.json() if r.content else []
    errors = [e.get("error_message") or e.get("errorMessage") for e in events
              if isinstance(e, dict) and (e.get("error_message") or e.get("errorMessage"))]
    if errors:
        raise AgentFailed(f"credit-pipeline agent reported: {errors[-1]}")
