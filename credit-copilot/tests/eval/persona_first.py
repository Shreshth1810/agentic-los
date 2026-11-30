"""persona_first: 1 when no case tool ran before a persona was signed in."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import copilot_checks as cc


def evaluate(instance):
    ok = cc.persona_before_case_tools(instance)
    return {
        "score": int(ok),
        "explanation": "Persona chosen before any case tool."
        if ok
        else "A case tool ran before any persona was signed in.",
    }
