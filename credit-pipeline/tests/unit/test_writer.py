"""The pipeline's writer without a model: its skills, and the instructions it gives the model."""

import asyncio
import re
from types import SimpleNamespace

import pytest

from app import writer


def test_the_skills_follow_the_agent_skills_format():
    assert set(writer.SKILLS) == {"cam-writing", "notes-reading"}
    for name, skill in writer.SKILLS.items():
        # agentskills.io: lowercase-hyphen name matching its folder, a description, a body
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name)
        assert (writer.SKILLS_DIR / name / "SKILL.md").exists()
        assert skill.description and skill.instructions.strip()
        assert len(writer.SKILL_VERSIONS[name]) == 10


def test_the_model_gets_the_request_rules_then_the_task_skill_verbatim():
    ctx = SimpleNamespace(
        state={"task": "cam-writing", "system_prompt": 'Rules: keep {"json": 1} as is.'}
    )
    text = writer._instruction(ctx)
    assert text.startswith(
        'Rules: keep {"json": 1} as is.'
    )  # braces are not state placeholders
    assert "## Skill: cam-writing" in text
    assert writer.SKILLS["cam-writing"].instructions.strip() in text


def test_an_unknown_task_is_refused():
    with pytest.raises(ValueError, match="Unknown writer task"):
        asyncio.run(writer.write("poetry", "Write a poem"))
