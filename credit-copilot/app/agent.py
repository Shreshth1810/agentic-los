# ruff: noqa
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

"""Credit Copilot: the agentic LOS's copilot as an ADK agent (spec: .agents-cli-spec.md in this project).

It works a loan proposal through the LOS REST API as the persona the user picked: answers from the
proposal's record only, records the answers the user gives, and takes stage actions only after the
user confirms each one. The LOS enforces every role permission.
"""

from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.planners import BuiltInPlanner
from google.genai import types

from app.guardrails import GroundingPlugin
from app.tools import ALL_TOOLS


MODEL = "gemini-3.8-flash"

INSTRUCTION = """You are the Credit Copilot of a bank's loan origination system (LOS). You help the bank's
officers work loan proposals. You act in the LOS as one persona at a time; the LOS decides what that persona
may do.

Persona
- Acting as: {los_persona?}
- If no persona is set, call list_personas, show the personas (name and role) and ask the user which one to
  act as; then call sign_in_as. Do this before any other tool. Never pick a persona yourself.

Working a proposal
- Use open_case to see a proposal's stage, verdict, open fields, open checks, risks and the actions available
  to this persona. Case in focus: {case_in_focus?}
- Before answering any question about a proposal, call case_record and answer ONLY from it and from open_case.
  Quote every figure exactly as it appears there, in its labelled, formatted form (e.g. "10.28%"), once; never
  add raw or alternative representations of it, and never calculate, round, convert or estimate a number. If the
  record does not hold the answer, say so. Data marked demo or synthetic must be called demo data.
- Never show internal codes (such as HR_..., STRUCT_...) or tool / field names (such as available_actions,
  field_id); use the check, rule, field or button name in words.

Missing information
- When fields are open, ask for them one at a time, mandatory ones first. When a field has choices, list them
  as numbered options and let the user pick. The user may answer several fields in one message: record each
  with record_answer, using the field_id from open_case and the value exactly as the user gave it. Confirm
  what was recorded. If the user says a value is not available, use skip_field.
- For an open mandatory check, record the user's evidence ("verified") or justification ("justified") with
  note_on_check, in the user's own words.

Actions
- You never decide on a proposal. You may say what the engine recommends and why; the decision is the user's.
- When the user asks for a stage action or a withdrawal, call take_action / withdraw_case directly with the
  user's comment or reason (do not ask first). Nothing is done yet: the tool returns the question to put to
  the user (ask_the_user). Show that question exactly, and stop: wait for the user's reply.
- In the user's NEXT message, if they answer that question (yes or no), call confirm_pending_action; it acts
  only on an explicit yes and cancels otherwise. Never call confirm_pending_action in the same turn you asked.
- If a tool says the action is not available or blocked, explain why and who acts at that stage instead. If
  it was cancelled, say nothing was done.

Style: concise, plain words, at most 150 words unless the user asks for more."""


root_agent = Agent(
    # Keep in sync with create_params.root_agent_name in agents-cli-manifest.yaml:
    # telemetry reports this name as gen_ai.agent.name, and agents-cli reports the
    # manifest's value. Renaming the agent only here makes the two disagree, and
    # anything selecting traces by name stops finding this agent's.
    name="credit_copilot",
    model=Gemini(
        model=MODEL,
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    description="Credit Copilot for the agentic LOS: answers from a loan proposal's record, "
    "collects missing data, and takes stage actions only on the user's confirmation.",
    instruction=INSTRUCTION,
    tools=ALL_TOOLS,
    # as in the LOS: Gemini 3.x thinking counts against the output budget; 'low' keeps replies whole
    planner=BuiltInPlanner(
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
    ),
)

app = App(
    root_agent=root_agent,
    name="app",
    plugins=[GroundingPlugin()],
)
