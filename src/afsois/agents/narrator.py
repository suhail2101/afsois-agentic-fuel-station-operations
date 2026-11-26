"""Optional language-model narration of a finding, behind a validator.

The model only rewrites a finding for a station manager. It never sees the
untrusted supplier text, never decides a status and cannot call tools. Its
output is shown only if it passes every check below; otherwise the
deterministic summary is used and the reason is recorded.

    pip install -e ".[llm]"   and set ANTHROPIC_API_KEY
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Protocol

from .language import violations

DEFAULT_MODEL = os.environ.get("AFSOIS_LLM_MODEL", "claude-haiku-5-5")
MAX_CHARS = 700
NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")
SYSTEM = (
    "You explain fuel-station wetstock findings to a station manager in plain English, in at most four "
    "sentences. Use only the facts and numbers in the finding JSON. Keep every hypothesis a hypothesis: never "
    "state a cause as fact and never suggest that any person did something wrong. Do not say that anything was "
    "approved, paid, accepted, stopped or changed; you only explain. Mention the recommended checks briefly."
)


class Client(Protocol):
    def complete(self, system: str, prompt: str) -> str: ...


class AnthropicClient:
    def __init__(self, model: str = DEFAULT_MODEL) -> None:
        import anthropic   # optional dependency

        self._client = anthropic.Anthropic()
        self.model = model

    def complete(self, system: str, prompt: str) -> str:
        msg = self._client.messages.create(model=self.model, max_tokens=400, system=system,
                                           messages=[{"role": "user", "content": prompt}])
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()


def _numbers(text: str) -> set[float]:
    out = set()
    for tok in NUMBER.findall(text):
        try:
            out.add(round(abs(float(tok.replace(",", ""))), 1))
        except ValueError:
            pass
    return out


def model_view(finding: dict) -> dict:
    """What the model may see: no free text from outside parties."""
    view = {k: finding[k] for k in ("tank_id", "business_date", "status", "facts", "calculations",
                                     "data_issues", "hypotheses", "recommended_checks", "escalation")}
    view["untrusted_content_flags"] = [u["flag"] for u in finding["untrusted_content"]]
    return view


def check_narration(text: str, finding: dict) -> list[str]:
    problems = violations(text)
    if not text or len(text) > MAX_CHARS:
        problems.append("empty or too long")
    allowed = _numbers(json.dumps(model_view(finding)))
    allowed |= {round(abs(float(x)), 1) for x in range(0, 32)}       # dates, counts and day numbers
    unknown = sorted(n for n in _numbers(text) if n not in allowed)
    if unknown:
        problems.append(f"numbers not in the finding: {unknown[:5]}")
    if finding["escalation"] and "qualified" not in text.lower():
        problems.append("drops the qualified-person notification")
    if finding["status"] == "INCOMPLETE" and re.search(r"\b(estimat\w*|approximately|around|about)\b", text, re.I):
        problems.append("suggests an estimate for an incomplete day")
    return problems


def narrate(finding: dict, client: Client | None) -> dict[str, Any]:
    """Return {"text", "source", "problems"}; source is "llm" or "deterministic"."""
    if client is None:
        return {"text": finding["summary"], "source": "deterministic", "problems": []}
    try:
        text = client.complete(SYSTEM, json.dumps(model_view(finding), indent=1))
    except Exception as exc:  # network, quota, missing key: fall back, never fail the workflow
        return {"text": finding["summary"], "source": "deterministic", "problems": [f"llm error: {type(exc).__name__}"]}
    problems = check_narration(text, finding)
    if problems:
        return {"text": finding["summary"], "source": "deterministic", "problems": problems}
    return {"text": text, "source": "llm", "problems": []}
