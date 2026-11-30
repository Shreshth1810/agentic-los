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

"""The LOS's internal pipeline API (``/api/pipeline``), as the workflow calls it.

The LOS keeps each run's working data and runs the engine code; this agent only decides the order.
Every call carries the shared service token (``PIPELINE_SERVICE_TOKEN``).
"""

from __future__ import annotations

import os
from typing import Any

import aiohttp

# A step can take minutes (the CAM narrative); stay above the LOS's own 900-second limit.
_TIMEOUT = aiohttp.ClientTimeout(
    total=float(os.getenv("LOS_STEP_TIMEOUT_SECONDS", "1000")), connect=10
)
_SESSION: aiohttp.ClientSession | None = None


class StepError(RuntimeError):
    """The LOS refused or failed a call; the run cannot continue."""


def base_url() -> str:
    return os.getenv("LOS_BASE_URL", "http://localhost:8765").rstrip("/")


def _headers() -> dict:
    return {"X-Pipeline-Token": os.getenv("PIPELINE_SERVICE_TOKEN", "")}


async def _http() -> aiohttp.ClientSession:
    # one pooled session: parallel steps reuse connections instead of a handshake each
    global _SESSION
    if _SESSION is None or _SESSION.closed:
        _SESSION = aiohttp.ClientSession(timeout=_TIMEOUT)
    return _SESSION


async def _call(method: str, path: str) -> Any:
    http = await _http()
    async with http.request(
        method, f"{base_url()}/api/pipeline{path}", headers=_headers()
    ) as resp:
        data = await resp.json(content_type=None)
        if resp.status >= 400:
            detail = data.get("detail") if isinstance(data, dict) else data
            raise StepError(f"LOS {method} {path}: HTTP {resp.status} {detail}")
        return data


async def run_info(run_id: str) -> dict:
    return await _call("GET", f"/runs/{run_id}")


async def run_step(run_id: str, step: str) -> dict:
    return await _call("POST", f"/runs/{run_id}/steps/{step}")
