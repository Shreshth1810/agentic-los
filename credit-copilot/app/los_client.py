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

"""The LOS REST API (``/api/flow``) as the agent calls it.

The agent never touches the LOS database: every read and write goes through the same API the
LOS web app uses, signed in as the persona the user picked. The LOS enforces what that persona
may do. The session token lives in the ADK session state (``los_token``); when the LOS has
expired it, the agent signs in again as the same persona once.
"""

from __future__ import annotations

import os
from typing import Any

import aiohttp

TOKEN_KEY = "los_token"
PERSONA_KEY = "los_persona"
_TIMEOUT = aiohttp.ClientTimeout(total=float(os.getenv("LOS_TIMEOUT_SECONDS", "150")))


def base_url() -> str:
    return os.getenv("LOS_BASE_URL", "http://localhost:8765").rstrip("/")


class LosError(Exception):
    """The LOS refused or failed a request; ``message`` is what the LOS said, in its words."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


async def _send(
    method: str, path: str, token: str | None = None, body: Any = None
) -> Any:
    headers = {"X-Flow-Session": token} if token else {}
    async with aiohttp.ClientSession(timeout=_TIMEOUT) as http:
        async with http.request(
            method, f"{base_url()}/api/flow{path}", json=body, headers=headers
        ) as resp:
            try:
                data = await resp.json(content_type=None)
            except Exception:
                data = {"detail": (await resp.text())[:300]}
            if resp.status >= 400:
                detail = data.get("detail") if isinstance(data, dict) else None
                if isinstance(detail, dict):
                    detail = detail.get("message") or detail.get("error") or str(detail)
                raise LosError(resp.status, str(detail or f"HTTP {resp.status}"))
            return data


async def directory() -> dict:
    return await _send("GET", "/directory")


async def sign_in(state: Any, user_id: str) -> dict:
    """Start an LOS session as ``user_id``; keeps the token and persona in the ADK state."""
    data = await _send("POST", "/session", body={"user_id": user_id})
    user = data.get("user") or {}
    state[TOKEN_KEY] = data.get("token")
    state[PERSONA_KEY] = {
        "id": user_id,
        "name": user.get("name"),
        "role": user.get("role"),
        "role_label": user.get("role_label"),
    }
    return state[PERSONA_KEY]


async def call(state: Any, method: str, path: str, body: Any = None) -> Any:
    """A signed-in call. Raises ``LosError(401, ...)`` when no persona is chosen yet."""
    token = state.get(TOKEN_KEY)
    if not token:
        raise LosError(401, "No persona chosen yet")
    try:
        return await _send(method, path, token, body)
    except LosError as e:
        persona = state.get(PERSONA_KEY) or {}
        if e.status != 401 or not persona.get("id"):
            raise
        # the LOS session expired: sign in again as the same persona, once
        await sign_in(state, persona["id"])
        return await _send(method, path, state.get(TOKEN_KEY), body)
