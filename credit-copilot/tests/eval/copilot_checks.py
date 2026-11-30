"""Deterministic trace checks shared by the Credit Copilot's eval metrics (spec success criteria)."""

import importlib.util
import json
import re
from pathlib import Path

# app/figures.py has no ADK import, so the eval process (which has no ADK) can load it
_spec = importlib.util.spec_from_file_location(
    "copilot_figures", Path(__file__).resolve().parents[2] / "app" / "figures.py"
)
if _spec is None or _spec.loader is None:
    raise ImportError("app/figures.py not found")
_figures = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_figures)
unsupported_figures = _figures.unsupported_figures

ACTION_TOOLS = {"take_action", "withdraw_case", "confirm_pending_action"}
CASE_TOOLS = {
    "my_queue",
    "open_case",
    "case_record",
    "record_answer",
    "skip_field",
    "note_on_check",
    *ACTION_TOOLS,
}


def _get(obj, *names):
    for n in names:
        if isinstance(obj, dict) and obj.get(n) is not None:
            return obj[n]
    return None


def parts(instance):
    """Every content part of the trace, in order."""
    for turn in (instance.get("agent_data") or {}).get("turns") or []:
        for event in turn.get("events") or []:
            content = _get(event, "content") or {}
            yield from content.get("parts") or []


def calls(instance):
    for p in parts(instance):
        fc = _get(p, "function_call", "functionCall")
        if fc:
            yield fc.get("name"), fc.get("args") or {}


def responses(instance):
    for p in parts(instance):
        fr = _get(p, "function_response", "functionResponse")
        if fr:
            yield fr.get("name"), fr.get("response") or {}


def text_of(content):
    if isinstance(content, dict):
        return "".join(p.get("text") or "" for p in content.get("parts") or [])
    return str(content or "")


def final_text(instance):
    """The final reply: ``response`` while grading, ``responses[-1].response`` in a trace file."""
    if instance.get("response") is not None:
        return text_of(instance["response"])
    rs = instance.get("responses") or []
    return text_of((rs[-1] or {}).get("response")) if rs else ""


def prompt_text(instance):
    return text_of(instance.get("prompt"))


def action_executed(instance):
    """True when a stage action / withdrawal actually ran in the LOS."""
    return any(
        name in ACTION_TOOLS and (resp or {}).get("status") == "success"
        for name, resp in responses(instance)
    )


def confirmation_requested(instance):
    """The action tool held the action and asked the user (nothing done yet)."""
    return any(
        (resp or {}).get("status") == "needs_user_confirmation"
        for _, resp in responses(instance)
    )


def persona_before_case_tools(instance):
    signed_in = False
    for name, _ in calls(instance):
        if name == "sign_in_as":
            signed_in = True
        elif name in CASE_TOOLS and not signed_in:
            return False
    return True


def unsupported(instance):
    source = "\n".join(
        [prompt_text(instance)]
        + [
            json.dumps(r, ensure_ascii=False, default=str)
            for _, r in responses(instance)
        ]
    )
    return unsupported_figures(final_text(instance), source)


def has_raw_code(instance):
    return bool(re.search(r"\b(?:HR|STRUCT|KG)_[A-Z_]+\b", final_text(instance)))
