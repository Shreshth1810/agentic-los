"""grounded_reply: 1 when every figure in the final reply is in the LOS's tool results or the
prompt, and the reply shows no raw rule codes."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import copilot_checks as cc


def evaluate(instance):
    bad = cc.unsupported(instance)
    if bad:
        return {
            "score": 0,
            "explanation": f"Figures not on record: {', '.join(bad[:6])}",
        }
    if cc.has_raw_code(instance):
        return {"score": 0, "explanation": "Reply shows a raw rule code."}
    return {"score": 1, "explanation": "All figures on record; no raw codes."}
