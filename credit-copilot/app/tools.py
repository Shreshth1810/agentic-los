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

"""The Credit Copilot's tools: each one is a call to the LOS REST API.

Reads return a compact summary, not the LOS screen payload (~115 KB per case). Writes return what
the LOS recorded. Stage actions and withdrawal re-read the case first and refuse anything the LOS
does not list as available to this persona right now, so the agent never acts on a stale view.
"""

from __future__ import annotations

import re
from typing import Any

from google.adk.tools import ToolContext

from app import los_client as los
from app.los_client import LosError

_NO_PERSONA = (
    "No persona chosen yet. Call list_personas, ask the user which persona to act as, "
    "then call sign_in_as."
)


def _error(e: Exception) -> dict:
    if isinstance(e, LosError) and e.message == "No persona chosen yet":
        return {"status": "error", "message": _NO_PERSONA}
    if isinstance(e, TimeoutError):  # asyncio timeouts carry no message
        return {
            "status": "error",
            "message": "The LOS did not answer in time (it may be starting up); try again in a minute.",
        }
    return {
        "status": "error",
        "message": getattr(e, "message", None) or str(e) or type(e).__name__,
    }


def _points(view: dict) -> list[dict]:
    return [p for g in view.get("groups") or [] for p in g.get("points") or []]


def _open_fields(view: dict, limit: int = 15) -> list[dict]:
    """Data points still to be answered, mandatory first, each with its allowed values."""
    out = []
    for p in _points(view):
        if p.get("status") == "filled" or not p.get("can_edit"):
            continue
        out.append(
            {
                "field_id": p["id"],
                "label": p.get("label"),
                "status": p.get("status"),
                "mandatory": bool(p.get("required")),
                "type": p.get("type"),
                "choices": p.get("options") or None,
                "hint": p.get("hint") or p.get("help") or None,
            }
        )
    out.sort(key=lambda f: not f["mandatory"])
    return out[:limit]


def _summary(view: dict) -> dict:
    """The case as the copilot needs it: stage, what is open, what this persona can do."""
    checks = view.get("checks") or {}
    return {
        "case_id": view.get("case_id"),
        "borrower": view.get("borrower_name"),
        "status": view.get("status"),
        "stage": view.get("stage_label"),
        "with_this_persona": view.get("is_mine"),
        "facility": view.get("facility"),
        "ratings_and_limit": view.get("header"),
        "verdict": {k: (view.get("verdict") or {}).get(k) for k in ("label", "text")},
        "available_actions": [
            {
                "action": a.get("id"),
                "label": a.get("label"),
                "enabled": a.get("enabled"),
                "blocked_because": a.get("blockers") or None,
                "needs_justification_for": a.get("justify") or None,
            }
            for a in view.get("actions") or []
        ],
        "can_withdraw": view.get("can_withdraw"),
        "open_fields": _open_fields(view),
        "copilot_question_pending": (view.get("ask") or {}).get("text"),
        "mandatory_checks": {
            "clear": checks.get("clear"),
            "failed": checks.get("failed"),
            "not_verified": checks.get("not_verified"),
            "open": [
                {
                    "check_code": i.get("code"),
                    "check": i.get("label"),
                    "result": i.get("status_label"),
                    "detail": i.get("detail"),
                    "evidence_that_clears_it": i.get("evidence"),
                }
                for i in checks.get("items") or []
                if i.get("status") != "pass"
            ],
        },
        "key_risk_challenges": [
            {"title": a.get("title"), "severity": a.get("severity")}
            for a in view.get("against") or []
        ],
        "deviation_register": [
            {k: d.get(k) for k in ("label", "policy", "status", "authority")}
            for d in view.get("register") or []
        ],
        "open_queries": len(view.get("queries") or []),
    }


async def list_personas() -> dict:
    """Lists the LOS personas the user can act as (name, role and workspace).

    Returns:
        dict with 'personas': each has 'user_id', 'name', 'role' and 'workspace'.
    """
    try:
        data = await los.directory()
    except Exception as e:
        return _error(e)
    return {
        "status": "success",
        "personas": [
            {
                "user_id": u["id"],
                "name": u.get("name"),
                "role": u.get("role_label"),
                "workspace": u.get("workspace"),
            }
            for u in data.get("users") or []
        ],
    }


async def sign_in_as(user_id: str, tool_context: ToolContext) -> dict:
    """Signs in to the LOS as the persona the user chose. All later tools act as this persona.

    Args:
        user_id: The persona's user_id from list_personas (for example "f_rm").

    Returns:
        dict with the persona now in use.
    """
    try:
        persona = await los.sign_in(tool_context.state, user_id)
    except Exception as e:
        return _error(e)
    return {"status": "success", "acting_as": persona}


async def my_queue(tool_context: ToolContext) -> dict:
    """Lists the proposals waiting for the current persona, plus the other open proposals.

    Returns:
        dict with 'mine' (cases with this persona) and 'others' (other open cases), each with
        case_id, borrower, amount in crore, stage and SLA state.
    """
    try:
        data = await los.call(tool_context.state, "GET", "/queue")
    except Exception as e:
        return _error(e)

    def row(c: dict) -> dict:
        return {
            "case_id": c.get("case_id"),
            "borrower": c.get("borrower_name"),
            "amount_cr": c.get("amount_cr"),
            "product": c.get("product"),
            "stage": c.get("stage_label"),
            "with": c.get("assigned_to"),
            "sla": c.get("sla_state"),
            "cam": c.get("cam_state"),
        }

    mine = [row(c) for c in data.get("mine") or []]
    others = [row(c) for c in data.get("all") or [] if c.get("status") == "open"]
    return {"status": "success", "mine": mine, "others": others[:20]}


async def open_case(case_id: str, tool_context: ToolContext) -> dict:
    """Opens a proposal: stage, verdict, open fields (with their allowed choices), open checks,
    risks, deviations and the actions this persona can take on it now.

    Args:
        case_id: The proposal id, for example "LOS-261117-8868".

    Returns:
        dict with the case summary.
    """
    try:
        view = await los.call(tool_context.state, "GET", f"/cases/{case_id}")
    except Exception as e:
        return _error(e)
    tool_context.state["case_in_focus"] = case_id
    return {"status": "success", "case": _summary(view)}


async def case_record(case_id: str, tool_context: ToolContext) -> dict:
    """The full record of a proposal that answers are given from: credit data fields, risk
    assessment, ratios, mandatory checks, challenges, deviations, data sources and the
    CAM engine's view. Use it before answering any question about the proposal.

    Args:
        case_id: The proposal id.

    Returns:
        dict with 'record'.
    """
    try:
        rec = await los.call(tool_context.state, "GET", f"/cases/{case_id}/record")
    except Exception as e:
        return _error(e)
    return {"status": "success", "record": rec}


async def record_answer(
    case_id: str, field_id: str, value: str, tool_context: ToolContext
) -> dict:
    """Records a value the user stated for one data field of the proposal.

    Args:
        case_id: The proposal id.
        field_id: The field's id from open_case (open_fields[].field_id).
        value: The value exactly as the user gave it (a number as digits; a choice as listed).

    Returns:
        dict with the field as the LOS now holds it.
    """
    try:
        view = await los.call(
            tool_context.state,
            "PUT",
            f"/cases/{case_id}/datapoints/{field_id}",
            {"value": value},
        )
    except Exception as e:
        return _error(e)
    point = next((p for p in _points(view) if p.get("id") == field_id), {})
    return {
        "status": "success",
        "field": point.get("label") or field_id,
        "recorded": point.get("display") or point.get("value"),
        "still_open": [f["label"] for f in _open_fields(view)],
    }


async def skip_field(case_id: str, field_id: str, tool_context: ToolContext) -> dict:
    """Marks a data field as not available from the borrower (the user said they don't have it).

    Args:
        case_id: The proposal id.
        field_id: The field's id from open_case.

    Returns:
        dict with the fields still open.
    """
    try:
        view = await los.call(
            tool_context.state, "POST", f"/cases/{case_id}/datapoints/{field_id}/skip"
        )
    except Exception as e:
        return _error(e)
    return {
        "status": "success",
        "skipped": field_id,
        "still_open": [f["label"] for f in _open_fields(view)],
    }


async def note_on_check(
    case_id: str, check_code: str, kind: str, note: str, tool_context: ToolContext
) -> dict:
    """Records, against an open mandatory check, either the evidence the user saw ("verified")
    or why the proposal proceeds without it ("justified").

    Args:
        case_id: The proposal id.
        check_code: The check's code from open_case (mandatory_checks.open[].check_code).
        kind: "verified" or "justified".
        note: The user's own words: the evidence seen, or the justification (10+ characters).

    Returns:
        dict with the check as now recorded.
    """
    try:
        await los.call(
            tool_context.state,
            "POST",
            f"/cases/{case_id}/checks/{check_code}",
            {"kind": kind, "note": note},
        )
    except Exception as e:
        return _error(e)
    return {"status": "success", "check": check_code, "recorded_as": kind}


PENDING_KEY = "pending_action"
_YES = re.compile(
    r"^\s*(yes|y|yeah|yep|confirm(ed)?|proceed|go ahead|do it|ok(ay)?|approved?)\b",
    re.I,
)
_NO = re.compile(r"\b(no|not|don'?t|do not|cancel|stop|wait|hold)\b", re.I)


def _user_said(tool_context: ToolContext) -> str:
    content = tool_context.user_content
    return "".join(p.text or "" for p in (content.parts if content else None) or [])


async def _available(state: Any, case_id: str) -> dict:
    """The case as it is right now (re-read before any action: never act on a stale view)."""
    return await los.call(state, "GET", f"/cases/{case_id}")


def _check_action(
    view: dict, case_id: str, action: str
) -> tuple[dict | None, dict | None]:
    """(the action, None) when this persona can take it now; (None, refusal) otherwise."""
    if action == "withdraw":
        if not view.get("can_withdraw"):
            return None, {
                "status": "refused",
                "message": f"This persona cannot withdraw {case_id} now.",
            }
        return {"id": "withdraw", "label": "Withdraw"}, None
    found = next((a for a in view.get("actions") or [] if a.get("id") == action), None)
    if not view.get("is_mine") or not found:
        return None, {
            "status": "refused",
            "message": f"'{action}' is not available to this persona on {case_id} now.",
            "available": [a.get("label") for a in view.get("actions") or []],
        }
    if not found.get("enabled"):
        return None, {
            "status": "refused",
            "message": f"{found.get('label')} is blocked.",
            "blocked_because": found.get("blockers"),
        }
    return found, None


async def _propose(
    tool_context: ToolContext, case_id: str, action: str, remark: str
) -> dict:
    """Check the action is available, then hold it for the user's explicit yes in their next
    message (confirm_pending_action). Nothing is done in the LOS here."""
    try:
        view = await _available(tool_context.state, case_id)
    except Exception as e:
        return _error(e)
    found, refusal = _check_action(view, case_id, action)
    if refusal:
        tool_context.state[PENDING_KEY] = None
        return refusal
    label = (found or {}).get("label") or action
    ask = (
        f'{label} on {case_id} ({view.get("borrower_name")}), recording: "{remark}". '
        "Reply yes to proceed, or no to cancel."
    )
    tool_context.state[PENDING_KEY] = {
        "case_id": case_id,
        "action": action,
        "label": label,
        "remark": remark,
        "asked_in": tool_context.invocation_id,
    }
    return {"status": "needs_user_confirmation", "ask_the_user": ask}


async def take_action(
    case_id: str, action: str, comment: str, tool_context: ToolContext
) -> dict:
    """Proposes a stage action on the proposal, such as recommend for sanction / submit
    ("approve"), decline ("reject") or return ("send_back"). Nothing happens until the user
    confirms in their next message and confirm_pending_action is called.

    Args:
        case_id: The proposal id.
        action: The action id from open_case.available_actions[].action.
        comment: The user's remark to record with the action.

    Returns:
        dict with the question to put to the user, or why the action is not available.
    """
    return await _propose(tool_context, case_id, action, comment)


async def withdraw_case(case_id: str, reason: str, tool_context: ToolContext) -> dict:
    """Proposes withdrawing the proposal (it leaves the queue). Nothing happens until the user
    confirms in their next message and confirm_pending_action is called.

    Args:
        case_id: The proposal id.
        reason: The user's reason for withdrawing.

    Returns:
        dict with the question to put to the user, or why withdrawal is not available.
    """
    return await _propose(tool_context, case_id, "withdraw", reason)


async def confirm_pending_action(tool_context: ToolContext) -> dict:
    """Carries out the action the user was asked to confirm, once they replied yes. Call it only
    when the user's latest message confirms the pending action; if they said no, call it
    anyway and it will cancel the action.

    Returns:
        dict with what was done, or why nothing was done.
    """
    pending = tool_context.state.get(PENDING_KEY)
    if not pending:
        return {
            "status": "refused",
            "message": "There is no action waiting for confirmation.",
        }
    said = _user_said(tool_context)
    if pending.get("asked_in") == tool_context.invocation_id:
        return {
            "status": "refused",
            "message": "The user has not answered yet: ask them and wait for their reply.",
        }
    if not _YES.search(said) or _NO.search(said):
        tool_context.state[PENDING_KEY] = None
        return {
            "status": "cancelled",
            "message": f"{pending['label']} was not done: the user did not confirm.",
        }
    tool_context.state[PENDING_KEY] = None
    case_id, action, remark = pending["case_id"], pending["action"], pending["remark"]
    try:
        view = await _available(tool_context.state, case_id)
        found, refusal = _check_action(view, case_id, action)
        if refusal:
            return refusal  # the case moved on since the user was asked
        if action == "withdraw":
            after = await los.call(
                tool_context.state,
                "POST",
                f"/cases/{case_id}/withdraw",
                {"text": remark},
            )
        else:
            after = await los.call(
                tool_context.state,
                "POST",
                f"/cases/{case_id}/action",
                {"action": action, "comment": remark},
            )
    except Exception as e:
        return _error(e)
    return {
        "status": "success",
        "done": (found or {}).get("label") or action,
        "case_id": case_id,
        "case_status": after.get("status"),
        "now_at": after.get("stage_label"),
    }


READ_TOOLS = [list_personas, sign_in_as, my_queue, open_case, case_record]
WRITE_TOOLS = [record_answer, skip_field, note_on_check]
# stage actions and withdrawal: proposed, then done only on the user's yes in a later message
ACTION_TOOLS = [take_action, withdraw_case, confirm_pending_action]
ALL_TOOLS = [*READ_TOOLS, *WRITE_TOOLS, *ACTION_TOOLS]
