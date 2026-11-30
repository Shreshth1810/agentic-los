"""The pipeline's writer: an ADK LlmAgent that does the CAM pipeline's model work, with the task's skill.

The LOS keeps the facts and the checks (src/application/agent_writer.py): it builds each prompt from verified
data, and checks the figures in every answer. This agent does the writing. Two tasks:

  cam-writing    one CAM narrative section (the CAM step asks for several at once)
  notes-reading  the notes to accounts of an annual report, in the structure the request gives

Each task's guidance is a skill in the Agent Skills format (app/skills/<name>/SKILL.md, agentskills.io), so a bank
changes it by editing a skill, not code. The writer is given its task's skill with the request, not left to look
it up with a tool: a lookup would add a model turn to every section.

Each request runs in a fresh session (requests are independent; nothing carries over between sections), with the
request's own temperature and output limit, and low thinking, as the LOS's own Gemini calls use.
"""

import hashlib
import uuid
from pathlib import Path

from google.adk.agents import Agent
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.models import Gemini, LlmRequest, LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.skills import load_skill_from_dir
from google.genai import types

MODEL = "gemini-3.8-flash"
APP_NAME = "writer"
SKILLS_DIR = Path(__file__).parent / "skills"

SKILLS = {
    s.name: s
    for s in (
        load_skill_from_dir(d)
        for d in sorted(SKILLS_DIR.iterdir())
        if (d / "SKILL.md").exists()
    )
}
# A skill's version: the LOS keys cached CAM sections by it, so editing a skill rewrites what it shapes.
SKILL_VERSIONS = {
    name: hashlib.sha256(s.instructions.encode("utf-8")).hexdigest()[:10]
    for name, s in SKILLS.items()
}


def _instruction(ctx: ReadonlyContext) -> str:
    """The request's own system prompt (the LOS's rules for the task), then the task's skill.

    A function, so ADK does not read ``{...}`` in the prompt or the skill as state placeholders.
    """
    skill = SKILLS.get(ctx.state.get("task") or "")
    parts = [ctx.state.get("system_prompt") or ""]
    if skill:
        parts.append(f"## Skill: {skill.name}\n\n{skill.instructions}")
    return "\n\n".join(p for p in parts if p.strip())


def _generation_settings(
    callback_context: CallbackContext, llm_request: LlmRequest
) -> LlmResponse | None:
    """The request's temperature and output limit, and low thinking (as the LOS's Gemini calls)."""
    cfg = llm_request.config or types.GenerateContentConfig()
    cfg.temperature = callback_context.state.get("temperature", 0.1)
    cfg.max_output_tokens = int(callback_context.state.get("max_tokens") or 1500)
    cfg.thinking_config = types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
    llm_request.config = cfg
    return None


writer_agent = Agent(
    name="cam_writer",
    model=Gemini(model=MODEL, retry_options=types.HttpRetryOptions(attempts=3)),
    description="Writes CAM sections and reads notes to accounts, from the data the LOS gives, with the task's skill.",
    instruction=_instruction,
    before_model_callback=_generation_settings,
)

_sessions = InMemorySessionService()
_runner = Runner(app_name=APP_NAME, agent=writer_agent, session_service=_sessions)


def info() -> dict:
    return {"model": MODEL, "skills": SKILL_VERSIONS}


async def write(
    task: str,
    prompt: str,
    system_prompt: str = "",
    temperature: float = 0.1,
    max_tokens: int = 1500,
) -> str:
    """The writer's answer to one request (its final text, thinking left out)."""
    if task not in SKILLS:
        raise ValueError(f"Unknown writer task '{task}'; skills: {sorted(SKILLS)}")
    session_id = uuid.uuid4().hex
    await _sessions.create_session(
        app_name=APP_NAME,
        user_id="los",
        session_id=session_id,
        state={
            "task": task,
            "system_prompt": system_prompt,
            "temperature": temperature,
            "max_tokens": max_tokens,
        },
    )
    text = ""
    try:
        async for event in _runner.run_async(
            user_id="los",
            session_id=session_id,
            new_message=types.Content(role="user", parts=[types.Part(text=prompt)]),
        ):
            if event.is_final_response() and event.content and event.content.parts:
                text = "".join(
                    p.text or "" for p in event.content.parts if not p.thought
                )
    finally:
        await _sessions.delete_session(
            app_name=APP_NAME, user_id="los", session_id=session_id
        )
    return text
