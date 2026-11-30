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

"""The figure check, with no ADK dependency (used by the guardrail plugin and the eval metrics).

Ported from the LOS's own check (src/engines/cam_llm_renderer._unsupported_figures and
src/services/observation_narrator.allowed_figures), so the agent holds itself to the same rule
as the built-in copilot.
"""

from __future__ import annotations

import re

_NUMBER = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?(?![\w])")
_DATA_NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
_CODE = re.compile(r"\b(?:HR|STRUCT|KG|RAT|EWS)_[A-Z0-9_]+\b")


def _allowed(source: str) -> str:
    """Stored signed (-76.3) but written as magnitudes; amounts with thousands separators."""
    unsigned = source.replace("-", " ")
    return " ".join((source, unsigned, re.sub(r"(?<=\d),(?=\d{3})", "", unsigned)))


def unsupported_figures(text: str, source: str) -> list[str]:
    """Figures in ``text`` that do not appear in ``source`` (same rule as the LOS copilot).

    A figure counts as supported if a source value equals it after rounding to the figure's
    precision, or as a fraction shown in percent (0.125 -> 12.5) or the reverse. Headings,
    years and small whole numbers (counts, list numbering, days) are ignored.
    """
    text = re.sub(r"(?<=\d)(?=[xX]\b)", " ", text)  # "1.19x": check the ratio too
    values = [float(v) for v in _DATA_NUMBER.findall(_allowed(source))]
    bad: list[str] = []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        for match in _NUMBER.finditer(line):
            token = match.group(0)
            try:
                value = float(token.replace(",", ""))
            except ValueError:
                continue
            decimals = len(token.split(".", 1)[1]) if "." in token else 0
            if decimals == 0 and (abs(value) <= 31 or 1900 <= value <= 2100):
                continue
            if (
                decimals
                and abs(value) < 30
                and line[max(0, match.start() - 1) : match.start()] == "("
            ):
                continue
            tol = 0.5 * 10**-decimals + 1e-9
            if any(
                abs(v - value) <= tol
                or abs(v * 100 - value) <= tol
                or abs(v / 100 - value) <= tol
                for v in values
            ):
                continue
            bad.append(token)
    return bad


def words_for_codes(text: str) -> str:
    """'HR_WILFUL_DEFAULTER' -> 'wilful defaulter' (no raw codes on screen)."""
    return _CODE.sub(
        lambda m: m.group(0).split("_", 1)[1].replace("_", " ").lower(), text
    )


def has_raw_code(text: str) -> bool:
    return bool(_CODE.search(text))
