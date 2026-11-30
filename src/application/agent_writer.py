"""The pipeline's model work done by the ADK credit-pipeline agent's writer (credit-pipeline/app/writer.py).

In a run the agent drives (PIPELINE_BACKEND=adk), the two pipeline steps that use a model, the notes reader and
the CAM narrative, get a provider whose ``generate`` asks the agent's writer: an ADK LlmAgent that works with the
task's skill (credit-pipeline/app/skills/: ``notes-reading``, ``cam-writing``). Everything around the model call
stays in the LOS, unchanged: the prompts and the data in them, the figures check and its corrective rewrite,
section checkpoints and parallel sections.

If the writer cannot answer (not reachable, error, empty), that one call goes to the LOS's own model provider,
so a CAM never fails because of the agent. ``PIPELINE_AGENT_WRITES=0`` keeps the model work in the LOS.
"""

from __future__ import annotations

import logging
import os
import threading

from src.application import pipeline_agent

log = logging.getLogger(__name__)

TASKS = {"notes_reader": "notes-reading", "narrative": "cam-writing"}   # pipeline step -> writer skill


def enabled() -> bool:
    return (os.getenv("PIPELINE_AGENT_WRITES") or "1").strip().lower() not in ("0", "false", "no", "off")


class AgentWriter:
    """An LLM provider (``generate`` / ``test_connection``) backed by the agent's writer, for one task."""

    _model_attr = "model"
    name = "adk_writer"

    def __init__(self, fallback, task: str):
        self.fallback = fallback                # the LOS's own provider: used when the writer cannot answer
        self.task = task
        self.model = getattr(fallback, getattr(fallback, "_model_attr", "model"), None) or "agent"
        self.model_id = self.model
        self.max_parallel_sections = getattr(fallback, "max_parallel_sections", None)
        self.model_routing = None               # the writer has one model: no routing to smaller ones
        self._info: dict | None = None
        self._down = False                      # the writer was not reachable: this run writes in the LOS
        self._lock = threading.Lock()

    # The CAM renderer keys section checkpoints by provider name and model: include the skill's version,
    # so editing a skill rewrites the sections it shapes.
    def _describe(self) -> dict:
        with self._lock:
            if self._info is None:
                url, headers = pipeline_agent._target()
                r = pipeline_agent._client().get(f"{url}/writer/info", headers=headers, timeout=60)
                r.raise_for_status()
                self._info = r.json()
                skill = (self._info.get("skills") or {}).get(self.task) or "none"
                self.model = f"{self._info.get('model', self.model)}+{self.task}@{skill}"
                self.model_id = self.model
            return self._info

    def _available(self) -> bool:
        if self._info is None and not self._down:
            try:
                self._describe()
            except Exception as e:
                self._down = True
                log.warning("[WRITER] agent writer not reachable (%s); the LOS's own model writes this run", e)
        return self._info is not None

    def test_connection(self) -> dict:
        if self._available():
            return {"status": "ok", "provider": self.name, "model": self._info.get("model")}
        return self.fallback.test_connection()

    def with_model(self, model):
        return self

    def generate(self, prompt: str, system_prompt: str = "", temperature: float = 0.1, max_tokens: int = 1500,
                 **kwargs) -> str:
        if self._available():
            try:
                url, headers = pipeline_agent._target()
                r = pipeline_agent._client().post(
                    f"{url}/writer/generate", headers=headers,
                    json={"task": self.task, "prompt": prompt, "system_prompt": system_prompt,
                          "temperature": temperature, "max_tokens": max_tokens})
                r.raise_for_status()
                text = (r.json() or {}).get("text") or ""
                if text.strip():
                    return text
                log.warning("[WRITER] %s: empty answer from the agent writer; the LOS's own model writes it", self.task)
            except Exception as e:
                log.warning("[WRITER] %s: agent writer failed (%s); the LOS's own model writes it", self.task, e)
        return self.fallback.generate(prompt=prompt, system_prompt=system_prompt, temperature=temperature,
                                      max_tokens=max_tokens, **kwargs)


def attach(pipeline) -> None:
    """Give the pipeline's model-using steps the agent writer (a real model only; tests' mock stays)."""
    if not enabled():
        return
    for agent in pipeline.agents:
        task = TASKS.get(agent.name)
        llm = getattr(agent, "llm", None)
        if task and llm is not None and getattr(llm, "name", "") != "mock" and not isinstance(llm, AgentWriter):
            agent.llm = AgentWriter(llm, task)
