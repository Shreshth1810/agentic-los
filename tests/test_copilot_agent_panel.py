"""The LOS chat panel answered by the ADK Credit Copilot (COPILOT_BACKEND=adk; credit-copilot/).

Starts the real thing: the LOS API in this process and the agent's own server (its own .venv, Gemini) as a
subprocess, then asks questions in a proposal's panel as a signed-in officer. Checks that the agent answers
from that proposal as that officer without asking who the user is, keeps the conversation between messages,
and that the LOS's own copilot answers when the agent cannot be reached.

The agent test calls Gemini (a few requests). Skipped when credit-copilot/.venv or its .env is missing.
"""

import os
import socket
import subprocess
import threading
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
AGENT_DIR = ROOT / "credit-copilot"
AGENT_PY = AGENT_DIR / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
E = "DLFR001"

pytestmark = pytest.mark.skipif(not (AGENT_PY.exists() and (AGENT_DIR / ".env").exists()),
                                reason="credit-copilot/.venv or .env not set up")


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
def mp():
    m = pytest.MonkeyPatch()
    yield m
    m.undo()


@pytest.fixture(scope="module")
def los(mp):
    import uvicorn

    from src.api.main import app

    port, agent_port = _free_port(), _free_port()
    mp.setenv("COPILOT_BACKEND", "adk")
    mp.setenv("COPILOT_AGENT_URL", f"http://127.0.0.1:{agent_port}")
    mp.delenv("COPILOT_AGENT_RESOURCE", raising=False)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    _wait(f"{base}/api/health")
    yield {"base": base, "agent_port": agent_port}
    server.should_exit = True


@pytest.fixture(scope="module")
def agent(los):
    env = {**os.environ, "LOS_BASE_URL": los["base"]}
    proc = subprocess.Popen([str(AGENT_PY), "-m", "uvicorn", "app.fast_api_app:app", "--host", "127.0.0.1",
                             "--port", str(los["agent_port"]), "--log-level", "warning"],
                            cwd=AGENT_DIR, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        _wait(f"http://127.0.0.1:{los['agent_port']}/list-apps")
        yield
    finally:
        proc.terminate()


@pytest.fixture()
def case(los):
    http = httpx.Client(base_url=los["base"] + "/api/flow", timeout=300)
    token = http.post("/session", json={"user_id": "f_rm"}).json()["token"]
    http.headers["X-Flow-Session"] = token
    view = http.post("/cases", json={"entity_id": E}).json()
    yield http, view["case_id"]
    http.post("/cases/delete", json={"case_ids": [view["case_id"]]})


def _answers(view: dict, by: str | None = None) -> list[str]:
    return [m["text"] for m in view["chat"] if m.get("kind") == "answer" and (by is None or m.get("provenance") == by)]


def _ask(http: httpx.Client, case_id: str, text: str) -> dict:
    r = http.post(f"/cases/{case_id}/chat", json={"message": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_panel_is_answered_by_the_agent_as_the_signed_in_officer(agent, case):
    http, cid = case
    view = _ask(http, cid, "What is the requested amount?")
    assert len(_answers(view, by="agent")) == 1, view["chat"]               # the agent answered, not the LOS
    answer = _answers(view)[-1]
    assert "500" in answer, answer                                       # from this proposal's record
    assert "which persona" not in answer.lower() and "sign in" not in answer.lower(), answer

    view = _ask(http, cid, "Which stage is this proposal at, and who holds it?")   # same conversation, same officer
    assert len(_answers(view, by="agent")) == 2
    answer = _answers(view)[-1].lower()
    assert "relationship manager" in answer or "you" in answer, answer


def test_the_builtin_copilot_answers_when_the_agent_is_down(los, case, mp):
    from src.flow import copilot as cp

    http, cid = case
    mp.setenv("COPILOT_AGENT_URL", f"http://127.0.0.1:{_free_port()}")      # nothing listens there
    real, cp.ask = cp.ask, lambda q, rec, llm, system_prompt=None: {"answer": "Built-in answer.", "mode": "ai"}
    try:
        view = _ask(http, cid, "What is the requested amount?")
    finally:
        cp.ask = real
        mp.setenv("COPILOT_AGENT_URL", f"http://127.0.0.1:{los['agent_port']}")
    assert _answers(view)[-1] == "Built-in answer."
