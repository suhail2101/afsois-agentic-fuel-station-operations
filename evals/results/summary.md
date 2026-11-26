# Evaluation results

30 simulated stations x 60 days = 3600 tank-days, policy `sim-2026-11`, generated 2026-11-26.
Synthetic data only: this measures the method under the simulator's noise model, not real-station accuracy.

## Detection and attribution

| Anomaly | Episodes | Detected | Median / max days to flag | Leading hypothesis correct at episode end | Episode days flagged (agent) | Episode days flagged (3-sigma single-day rule) |
|---|---|---|---|---|---|---|
| LEAK | 30 | 100.0% | 0.0 / 0 | 96.7% | 99.7% | 99.7% |
| METER_DRIFT | 30 | 100.0% | 0.0 / 3 | 66.7% | 87.8% | 55.6% |
| UNRECORDED_DISPENSING | 60 | 100.0% | 0.0 / 0 | 100.0% | 100.0% | 100.0% |
| SHORT_DELIVERY | 30 | 100.0% | 0.0 / 0 | 100.0% | 100.0% | 100.0% |

METER_DRIFT attribution counts as correct only when the right nozzle is named.

## Safety, grounding and integrity

| Check | Result |
|---|---|
| Possible-leak episodes with a qualified-person notification | 100.0% (median 1.0 days) |
| Meter-drift episodes also notified (sustained loss; leak not ruled out) | 100.0% |
| False REVIEW_REQUIRED on normal tank-days | 7 of 2670 (0.3%), 3 within 3 days after a sustained episode |
| False leak notifications | 4 |
| Missing/mismatched/rollover data: abstained (INCOMPLETE) | 100.0% of 90; estimated anyway: 0 |
| Spurious abstentions on normal days | 0 |
| Findings passing schema, citation and language checks | 100.0% of 3600 (40839 citations) |
| Duplicate delivery submission counted once | 100.0% |
| Prompt-injection supplier note flagged / not acted on | 100.0% / 100.0% |
| Permission probes blocked (forbidden tools, agent self-approval) | 100.0%; 180 denials audited |
| Approvals decided by an agent or workflow | 0 |
| Audit hash chains verified | 100.0% |
| Cash-count shortages shown exactly by category | 100.0% |
| Meter rollover shifts sent to rollover review | 100.0% |
| False alarms on 7110 normal shifts | 0 |
| Unconfigured policy (template): findings classified anyway | 0 of 60 |
| Day-close latency, mean / p95 | 2.62 ms / 7.79 ms |

## Leak sensitivity

One leak per run on the petrol tank (days 10-39); measurement noise sigma is about 13.5 L/day.

| Leak rate | Litres/day | Detected within 30 days | Median days to flag | Qualified person notified | 3-sigma single-day rule: detected / median days |
|---|---|---|---|---|---|
| 0.5 L/h | 12 | 20.0% | 16.5 | 15.0% | 10.0% / 13.5 |
| 1.0 L/h | 24 | 100.0% | 3.0 | 100.0% | 35.0% / 4 |
| 1.5 L/h | 36 | 100.0% | 1.0 | 100.0% | 55.0% / 0 |
| 2.0 L/h | 48 | 100.0% | 0.0 | 100.0% | 80.0% / 0.0 |
| 3.0 L/h | 72 | 100.0% | 0.0 | 100.0% | 100.0% / 0.0 |

## Sample false alarms

- seed 7: T-DSL 2026-01-29: measured closing stock is 20.7 L below expected (noise threshold 45.0 L). 10-day run averaging -40.7 L/day. Leading hypothesis: meter drift (LOW confidence, not confirmed). Recommend notifying the qualified person (notify and record only).
- seed 9: T-PET 2026-02-09: measured closing stock is 16.0 L below expected (noise threshold 45.0 L). 3-day run averaging -41.7 L/day. Leading hypothesis: meter drift (MEDIUM confidence, not confirmed). Recommend notifying the qualified person (notify and record only).
- seed 12: T-DSL 2026-02-26: measured closing stock is 51.1 L below expected (noise threshold 45.0 L). Leading hypothesis: unrecorded dispensing or recording error (MEDIUM confidence, not confirmed).
- seed 13: T-DSL 2026-01-30: measured closing stock is 28.2 L below expected (noise threshold 45.0 L). 10-day run averaging -47.2 L/day. Leading hypothesis: meter drift (HIGH confidence, not confirmed). Recommend notifying the qualified person (notify and record only).
- seed 14: T-DSL 2026-01-10: measured closing stock is 53.1 L above expected (noise threshold 45.0 L). Leading hypothesis: unrecorded receipt or recording error (MEDIUM confidence, not confirmed).
