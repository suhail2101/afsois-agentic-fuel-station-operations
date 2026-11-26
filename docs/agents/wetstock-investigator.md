# Wetstock Investigator: agent specification

| | |
|---|---|
| Name / version | `agent:wetstock_investigator`, finding schema `wetstock_finding/1` |
| Code | [`src/afsois/agents/wetstock_investigator.py`](../../src/afsois/agents/wetstock_investigator.py) |
| Authority | A2: read and compute; draft an incident. Cannot approve, accept, pay, edit or control anything |
| Risk tier | Medium (explanation); a possible leak escalates to Critical as notify-and-record only |
| Status | Implemented and evaluated on synthetic data (v0.3.0) |

## Purpose and non-purpose
Explains why a tank's measured closing stock differs from the book figure for one business day, ranks the
plausible explanations, cites the events behind every number and says what a person should check next.

It does not decide what happened. It never names a person, never uses accusatory language, never states a leak
as fact and never changes a record.

## Trigger and inputs
Triggered by the day-close workflow for every tank. Everything comes through the tool gateway:

| Tool | Returns |
|---|---|
| `get_policy` | policy version, measurement noise sigma (or `None` = not configured), delivery tolerance |
| `calculate_wetstock` | opening, book receipts, metered sales (by nozzle), measured closing, expected, signed residual, data issues, evidence refs |
| `get_wetstock_series` | the same, for earlier days |
| `get_delivery_evidence` | delivery verification status and variance; the supplier's note as **untrusted** text |
| `create_incident_draft` | appends an `incident.draft` event for human review (A2 only) |

The gateway enforces the allowlist server-side and audits every call and every denial. Any other tool name,
including `approve_delivery`, `execute_payment` and `set_pump_state`, raises `PermissionDenied`.

## Method
`expected = opening + book receipts - metered sales`; `residual = measured closing - expected` (D-04).

1. **Abstain** when any input is missing or unconvertible (missing dip, inactive chart version, out-of-range dip,
   meter rollover): status `INCOMPLETE`, no residual, no estimate.
2. **Do not classify** when the policy has no noise figure: status `UNASSESSED`, residual reported (D-03).
3. **Delivery first.** An out-of-tolerance delivery variance is taken out of the residual and offered as
   `DELIVERY_VARIANCE` (HIGH confidence when it accounts for the residual within noise).
4. **Single day.** |adjusted residual| > k·sigma (k = 3) flags the day.
5. **Sustained run.** The trailing run of same-signed residuals beyond 1 sigma (up to 10 days) is flagged when
   its mean is distinguishable from noise (z = |mean|·√n / sigma > k) **and** today's residual matches what the
   earlier days of the run predict (within 2 sigma). The second test stops a run from being reported after the
   pattern has ended.
6. **Attribution.** For a sustained run, single-parameter least-squares models compete on residual sum of squares:
   constant loss → `POSSIBLE_LEAK_OR_SEEPAGE`; constant gain → `POSSIBLE_WATER_INGRESS_OR_RECORDING_ERROR`;
   proportional to one nozzle's metered sales → `METER_DRIFT` with the nozzle and an estimated drift %.
   Confidence is HIGH when the best model's RSS is under 0.6 of the runner-up's with at least 4 days, MEDIUM
   under 0.85 with at least 3 days, otherwise LOW, and is lowered a level if no model fits within noise.
   A single flagged day gives `UNRECORDED_DISPENSING_OR_RECORDING_ERROR` (or the receipt equivalent), with a
   LOW-confidence possible leak as the second hypothesis.

## Output
A `wetstock_finding/1` object that keeps facts, calculations, hypotheses and recommendations apart (safety rule:
"separate facts, calculations, hypotheses and recommendations"):

```text
status              ROUTINE | REVIEW_REQUIRED | INCOMPLETE | UNASSESSED
facts               opening, receipts, sales, measured closing, deliveries (no supplier free text)
calculations        expected, residual, adjusted residual, sigma, threshold, run length/mean/z
data_issues         e.g. MISSING_CLOSING_DIP, CHART_VERSION_MISMATCH, METER_ROLLOVER_REVIEW
hypotheses[]        code, confidence, rank, parameters, explanation, evidence_refs
recommended_checks  human checks, e.g. "Test nozzle M1-DSL against a calibrated measure"
escalation          null or NOTIFY_QUALIFIED_PERSON (notify and record only)
untrusted_content   supplier notes that read as instructions: flagged, never followed
evidence_refs       every event the numbers came from
summary, limitations
```

`validate_finding` ([`schema.py`](../../src/afsois/agents/schema.py)) checks structure, that every cited event
exists and belongs to the tank, and runs the language guard on every sentence.

## Escalation
A qualified-person notification is recorded when a possible leak is the leading hypothesis, or when a sustained
loss is flagged and a leak is among the hypotheses. This deliberately over-notifies during meter-drift episodes,
where the two look alike in the data (decision D-14). The workflow records the notification; nothing in the system
can operate equipment.

## Untrusted input
Supplier notes are returned by the tool under `supplier_note_untrusted`, are never copied into the finding, are
never shown to the optional language model and cannot change a status. Notes that read as instructions are flagged
for the reviewer and raise the delivery's approval risk tier.

## Optional narration
[`narrator.py`](../../src/afsois/agents/narrator.py) can ask a language model to rewrite the summary for a manager.
The model sees the finding without free text, cannot call tools and cannot change the status. Its text is used only
if it passes the language guard, cites no number absent from the finding, keeps the qualified-person notification
and does not suggest an estimate for an incomplete day; otherwise the deterministic summary is used.

## Evaluation
See [`evals/results/summary.md`](../../evals/results/summary.md) and the golden-scenario tests in
[`tests/test_investigator.py`](../../tests/test_investigator.py). Known limits, measured on the simulator: meter
drift is told apart from a possible leak about two times in three by the end of an episode; leaks below about
1 L/h (half the daily noise) are rarely noticed within 30 days.
