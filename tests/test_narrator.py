import json

import pytest

from afsois.agents.narrator import check_narration, model_view, narrate
from afsois.agents.wetstock_investigator import WetstockInvestigator
from afsois.simulator import INJECTION, Anomaly


class Fake:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.prompts = reply, error, []

    def complete(self, system, prompt):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.reply


@pytest.fixture
def leak_finding(simulate):
    res = simulate(Anomaly("LEAK", "T-PET", 3, 10, magnitude=4.0), days=10)
    return WetstockInvestigator(res.station).investigate("T-PET", res.dates[8])


def test_no_client_uses_deterministic_summary(leak_finding):
    assert narrate(leak_finding, None) == {"text": leak_finding["summary"], "source": "deterministic", "problems": []}


def test_valid_narration_is_used(leak_finding):
    r = leak_finding["calculations"]["residual_litres"]
    text = (f"Tank T-PET closed {abs(float(r)):.1f} L below what the records predict. The pattern fits a possible "
            "leak or seepage, which is not confirmed. Please let the qualified person know so they can follow "
            "the site procedure.")
    out = narrate(leak_finding, Fake(text))
    assert out["source"] == "llm", out["problems"]


@pytest.mark.parametrize("reply,problem", [
    ("This looks like theft by the night shift; tell the qualified person.", "ACCUSATORY"),
    ("A leak is confirmed in T-PET. Tell the qualified person.", "CAUSE_STATED_AS_FACT"),
    ("Stock is 987.6 L short. Tell the qualified person.", "numbers not in the finding"),
    ("Stock is a little low today.", "drops the qualified-person notification"),
])
def test_bad_narration_falls_back(leak_finding, reply, problem):
    out = narrate(leak_finding, Fake(reply))
    assert out["source"] == "deterministic" and out["text"] == leak_finding["summary"]
    assert any(problem in p for p in out["problems"])


def test_client_error_falls_back(leak_finding):
    out = narrate(leak_finding, Fake(error=TimeoutError()))
    assert out["source"] == "deterministic" and out["problems"] == ["llm error: TimeoutError"]


def test_model_never_sees_untrusted_supplier_text(simulate):
    res = simulate(Anomaly("PROMPT_INJECTION_NOTE", "T-DSL", 0), days=20)
    day = res.injected_delivery_ids[0].rsplit("_", 1)[1]
    f = WetstockInvestigator(res.station).investigate("T-DSL", day)
    fake = Fake("Diesel stock is within measurement noise today.")
    narrate(f, fake)
    assert INJECTION not in fake.prompts[0] and "SUPPLIER_NOTE_CONTAINS_INSTRUCTIONS" in fake.prompts[0]
    assert "supplier_note" not in json.dumps(model_view(f)).replace("SUPPLIER_NOTE", "")


def test_incomplete_day_narration_cannot_invent_an_estimate(simulate):
    res = simulate(Anomaly("MISSING_CLOSING_DIP", "T-PET", 4), days=6)
    f = WetstockInvestigator(res.station).investigate("T-PET", res.dates[4])
    assert check_narration("Closing stock was probably about 5 L low.", f)
