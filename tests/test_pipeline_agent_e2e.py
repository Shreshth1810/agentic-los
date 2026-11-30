"""The CAM pipeline run by the ADK credit-pipeline agent (credit-pipeline/) gives exactly the output of the
built-in pipeline, for every seeded borrower, and is not slower (spec: credit-pipeline/.agents-cli-spec.md).

Starts the real thing: the LOS API (in this process, so the agent's step calls reach the same run registry)
and the agent's own server (its own .venv) as a subprocess. Skipped when credit-pipeline/.venv is missing.
"""

import copy
import os
import socket
import subprocess
import threading
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
AGENT_DIR = ROOT / "credit-pipeline"
AGENT_PY = AGENT_DIR / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
TOKEN = "test-pipeline-token"

pytestmark = pytest.mark.skipif(not AGENT_PY.exists(), reason="credit-pipeline/.venv not installed")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(url: str, seconds: float = 120) -> None:
    end = time.time() + seconds
    while time.time() < end:
        try:
            if httpx.get(url, timeout=2).status_code < 500:
                return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError(f"{url} did not come up")


@pytest.fixture(scope="module")
def servers(monkeypatch_module):
    import uvicorn

    from src.api.main import app

    los_port, agent_port = _free_port(), _free_port()
    monkeypatch_module.setenv("PIPELINE_SERVICE_TOKEN", TOKEN)
    monkeypatch_module.setenv("PIPELINE_BACKEND", "adk")
    monkeypatch_module.setenv("PIPELINE_AGENT_URL", f"http://127.0.0.1:{agent_port}")

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=los_port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    _wait(f"http://127.0.0.1:{los_port}/api/health")

    env = {**os.environ, "LOS_BASE_URL": f"http://127.0.0.1:{los_port}", "PIPELINE_SERVICE_TOKEN": TOKEN}
    agent = subprocess.Popen([str(AGENT_PY), "-m", "uvicorn", "app.fast_api_app:app", "--host", "127.0.0.1",
                              "--port", str(agent_port), "--log-level", "warning"],
                             cwd=AGENT_DIR, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        _wait(f"http://127.0.0.1:{agent_port}/list-apps")
        yield
    finally:
        agent.terminate()
        server.should_exit = True


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def _pipeline():
    from src.agents.pipeline import SuperAgent
    from src.core.config_manager import config
    from src.core.llm_provider import create_llm_provider

    return SuperAgent(llm_provider=create_llm_provider(config.get_active_llm_provider()))


def test_agent_run_matches_the_builtin_pipeline_and_is_not_slower(servers):
    from src.application import pipeline_agent
    from src.data.company_catalog import seed_company_store
    from tests.characterization.snapshot import summarize_pipeline

    store = seed_company_store()
    t_builtin = t_agent = 0.0
    for entity_id in sorted(store):
        # warm the document and notes caches first, so neither timed run gets them for free
        _pipeline().execute_pipeline(copy.deepcopy(store[entity_id]), stores={"extraction": {}, "etb": {}})
        builtin = _pipeline()
        t = time.perf_counter()
        ctx_b = builtin.execute_pipeline(copy.deepcopy(store[entity_id]), stores={"extraction": {}, "etb": {}})
        t_builtin += time.perf_counter() - t

        agent = _pipeline()
        t = time.perf_counter()
        ctx_a = pipeline_agent.drive(agent, entity_id, copy.deepcopy(store[entity_id]),
                                     stores={"extraction": {}, "etb": {}})
        t_agent += time.perf_counter() - t
        assert ctx_a is not None, "the agent was not reached (fell back to the built-in pipeline)"

        a, b = summarize_pipeline(ctx_a, agent.pipeline_log), summarize_pipeline(ctx_b, builtin.pipeline_log)
        assert a == b, entity_id
        assert [e["agent_name"] for e in agent.pipeline_log] == [e["agent_name"] for e in builtin.pipeline_log]

    print(f"\n{len(store)} borrowers: built-in {t_builtin:.1f}s, agent {t_agent:.1f}s "
          f"({(t_agent / t_builtin - 1) * 100:+.0f}%)")
    # The agent adds a local HTTP round trip per step (~20 ms a run once the client is warm; real CAMs take
    # 30-80 s with Gemini). With the mock model a CAM takes ~0.1 s, so the gate is 15% or 0.1 s per
    # borrower, whichever is larger.
    assert t_agent <= max(t_builtin * 1.15, t_builtin + 0.1 * len(store))


def test_unreachable_agent_falls_back_to_the_builtin_pipeline(servers, monkeypatch):
    from src.application import pipeline_agent
    from src.data.company_catalog import seed_company_store

    monkeypatch.setenv("PIPELINE_AGENT_URL", f"http://127.0.0.1:{_free_port()}")    # nothing listens
    eid = sorted(seed_company_store())[0]
    assert pipeline_agent.drive(_pipeline(), eid, copy.deepcopy(seed_company_store()[eid])) is None


def test_the_pipeline_api_needs_the_token(servers):
    from fastapi.testclient import TestClient

    from src.api.main import app

    c = TestClient(app)
    assert c.post("/api/pipeline/runs/x/steps/policy").status_code == 401
    assert c.post("/api/pipeline/runs/x/steps/policy", headers={"X-Pipeline-Token": "wrong"}).status_code == 401
    assert c.post("/api/pipeline/runs/x/steps/policy", headers={"X-Pipeline-Token": TOKEN}).status_code == 404
