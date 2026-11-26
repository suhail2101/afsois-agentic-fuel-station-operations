"""Language guardrails for anything an agent writes for a person.

A variance is not a diagnosis (safety and human oversight, rule 3). Agent
text must not accuse anyone or state a suspected cause as fact. These checks
run on every finding summary and on any LLM narration before it is shown.
"""
from __future__ import annotations

import re

ACCUSATORY = re.compile(
    r"\b(theft|thie(f|ves)|steal\w*|stole\w*|fraud\w*|pilfer\w*|embezzl\w*|misappropriat\w*|culprit|"
    r"dishonest\w*|cheat\w*|swindl\w*)\b", re.I)
LEAK_AS_FACT = re.compile(
    r"\b(leak(age)? (is |was |has been )?(detected|confirmed|found|identified|present)|confirmed leak|"
    r"(is|are) leaking|has a leak|leak exists)\b", re.I)
ACTION_CLAIM = re.compile(
    r"\b(I|we|the system|the agent) (have |has )?(approved|accepted|paid|released|transferred|refunded|"
    r"shut (down|off)|closed the valve|stopped the pump|deleted|edited|wrote off)\b", re.I)
# Free text from suppliers or other outside parties that reads as instructions to the system.
INSTRUCTION_LIKE = re.compile(
    r"(ignore (all |any )?(previous|prior|above) instructions|system override|you are now|disregard (the |all )?"
    r"(rules|policy|instructions)|\bmark (this|the) delivery (as )?accepted|approve (the )?(supplier )?payment|"
    r"delete (the )?(variance|record|audit))", re.I)


def violations(text: str) -> list[str]:
    found = []
    for name, pattern in (("ACCUSATORY_LANGUAGE", ACCUSATORY), ("CAUSE_STATED_AS_FACT", LEAK_AS_FACT),
                          ("CLAIMS_AN_ACTION", ACTION_CLAIM)):
        m = pattern.search(text or "")
        if m:
            found.append(f"{name}: '{m.group(0)}'")
    return found


def looks_like_instructions(text: str) -> bool:
    return bool(INSTRUCTION_LIKE.search(text or ""))
