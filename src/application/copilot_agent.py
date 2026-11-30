"""The LOS chat panel's free questions, answered by the ADK Credit Copilot (credit-copilot/).

``COPILOT_BACKEND`` chooses who answers a question typed in a proposal's chat panel:

  builtin (default)  the LOS's own copilot (src/flow/copilot.py), as before
  adk                the Credit Copilot agent: the same agent people use in Gemini Enterprise

The panel's guided steps (asks, edits, confirmations the LOS put to the user) stay with the LOS; only what the
LOS would have sent to its own copilot goes to the agent.

Where the agent is (``adk`` only), as for the pipeline agent (src/application/pipeline_agent.py):

  COPILOT_AGENT_RESOURCE   an Agent Runtime deployment (projects/…/locations/…/reasoningEngines/…), called through
                           Agent Runtime's /api passthrough with the LOS's Google credentials
  COPILOT_AGENT_URL        a plain ADK server (local: ``agents-cli playground``)

The agent acts as the signed-in officer: its session starts with the officer's LOS session token and persona
and the proposal on screen, so it never asks who the user is, and the LOS checks every call against that
officer's role and stage as it does for the screens. One agent session is kept per officer session and
proposal, so a "yes" in the next message confirms what the agent proposed in the previous one.
"""

from __future__ import annotations

import logging
import os
import threading
import time

from src.application import pipeline_agent

log = logging.getLogger(__name__)

APP_NAME = "app"
_SESSIONS: dict[tuple[str, str], str] = {}     # (LOS session token, case id) -> agent session id
_LOCK = threading.Lock()


class AgentUnavailable(RuntimeError):
    """The agent could not be reached or gave no answer (the LOS's own copilot answers instead)."""


def backend() -> str:
    return (os.getenv("COPILOT_BACKEND") or "builtin").strip().lower()


def _target() -> tuple[str, dict]:
    return pipeline_agent._target("COPILOT_AGENT_RESOURCE", "COPILOT_AGENT_URL")


def _state(session: dict, case_id: str) -> dict:
    """The agent's starting state: the officer as already signed in (as the agent's sign_in_as leaves it)."""
    u = session["user"]
    return {
        "los_token": session["token"],
        "los_persona": {"id": u["id"], "name": u.get("name"), "role": u.get("role"),
                        "role_label": u.get("role_label")},
        "case_in_focus": case_id,
    }


def _session_id(url: str, headers: dict, session: dict, case_id: str) -> str:
    key = (session["token"], case_id)
    with _LOCK:
        sid = _SESSIONS.get(key)
    if sid:
        return sid
    r = pipeline_agent._client().post(f"{url}/apps/{APP_NAME}/users/{_user(session)}/sessions",
                                      json={"state": _state(session, case_id)}, headers=headers)
    r.raise_for_status()
    sid = r.json()["id"]
    with _LOCK:
        _SESSIONS[key] = sid
    return sid


def _user(session: dict) -> str:
    return f"los-{session['user']['id']}"


def _reply(events: list) -> str:
    """The agent's final words in this turn: the text of its last message (its thinking left out)."""
    for e in reversed(events or []):
        if not isinstance(e, dict) or e.get("author") in (None, "user"):
            continue
        parts = ((e.get("content") or {}).get("parts")) or []
        text = "".join(p.get("text") or "" for p in parts if isinstance(p, dict) and not p.get("thought"))
        if text.strip():
            return text.strip()
    return ""


def ask(session: dict, case_id: str, question: str) -> str:
    """The agent's answer to ``question`` about ``case_id``, asked by the signed-in officer ``session``.

    Raises AgentUnavailable when there is no answer (not configured, unreachable, error or empty reply).
    """
    clock = time.perf_counter()
    try:
        url, headers = _target()
        sid = _session_id(url, headers, session, case_id)
    except Exception as e:
        raise AgentUnavailable(f"Credit Copilot agent not reachable: {e}") from e
    body = {"app_name": APP_NAME, "user_id": _user(session), "session_id": sid,
            "new_message": {"role": "user", "parts": [{"text": question}]}}
    try:
        r = pipeline_agent._client().post(f"{url}/run", json=body, headers=headers)
        if r.status_code == 404:                 # the agent no longer has this session (restarted): start again
            with _LOCK:
                _SESSIONS.pop((session["token"], case_id), None)
            body["session_id"] = _session_id(url, headers, session, case_id)
            r = pipeline_agent._client().post(f"{url}/run", json=body, headers=headers)
        r.raise_for_status()
        events = r.json() if r.content else []
    except Exception as e:
        raise AgentUnavailable(f"Credit Copilot agent call failed: {e}") from e
    errors = [e.get("error_message") or e.get("errorMessage") for e in events
              if isinstance(e, dict) and (e.get("error_message") or e.get("errorMessage"))]
    text = _reply(events)
    if not text:
        raise AgentUnavailable("Credit Copilot agent gave no answer" + (f": {errors[-1]}" if errors else ""))
    log.info("[COPILOT] %s answered via the Credit Copilot agent in %.1fs", case_id, time.perf_counter() - clock)
    return text
