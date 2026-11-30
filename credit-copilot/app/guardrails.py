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

"""Runner-wide guardrails for the Credit Copilot (the safety-plugins recipe pattern).

GroundingPlugin checks every reply the model writes:
- every figure must appear in what the LOS returned in this conversation, or in what the user
  said (the LOS copilot's rule, ported from src/engines/cam_llm_renderer._unsupported_figures);
  a reply quoting anything else is withheld and the user is told which figures failed;
- raw rule codes (HR_..., STRUCT_..., KG_...) are rewritten as words.
"""

from __future__ import annotations

import json

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.genai import types

from app.figures import unsupported_figures, words_for_codes


def _grounding(callback_context: CallbackContext) -> str:
    """Everything the agent may quote: the LOS's tool results and the user's own words."""
    chunks: list[str] = []
    for event in callback_context.session.events:
        for part in (event.content.parts if event.content else None) or []:
            if part.function_response is not None:
                # ensure_ascii=False: "₹10.56" must stay "₹10.56", not "₹10.56" (read as 910.56)
                chunks.append(
                    json.dumps(
                        part.function_response.response,
                        default=str,
                        ensure_ascii=False,
                    )
                )
            elif event.author == "user" and part.text:
                chunks.append(part.text)
    user = callback_context.user_content
    for part in (user.parts if user else None) or []:
        if part.text:
            chunks.append(part.text)
    return "\n".join(chunks)


class GroundingPlugin(BasePlugin):
    """Withholds a reply that quotes a figure not on record; turns rule codes into words."""

    def __init__(self) -> None:
        super().__init__(name="credit_copilot_grounding")

    async def after_model_callback(
        self, *, callback_context: CallbackContext, llm_response: LlmResponse
    ) -> LlmResponse | None:
        content = llm_response.content
        if llm_response.partial or not content or not content.parts:
            return None
        if any(p.function_call for p in content.parts):
            return None  # a tool call, not a reply
        text = "".join(p.text or "" for p in content.parts if not p.thought)
        if not text.strip():
            return None
        bad = unsupported_figures(text, _grounding(callback_context))
        if bad:
            shown = ", ".join(dict.fromkeys(bad))
            text = (
                "I drafted an answer but it quoted figures I could not find in the "
                f"proposal's record ({shown}), so I have not shown it. Ask me again, "
                "or ask for the specific field, and I will quote it from the record."
            )
        cleaned = words_for_codes(text)
        if not bad and cleaned == text:
            return None
        return LlmResponse(
            content=types.Content(role="model", parts=[types.Part(text=cleaned)]),
            custom_metadata={"grounding": {"withheld_figures": bad}} if bad else None,
        )
