# Evaluation

```bash
python evals/run_evals.py            # 30 seeds x 60 days + leak sensitivity sweep (~15 s)
python evals/run_evals.py --check    # also exit non-zero if a hard invariant fails (used in CI)
```

Results: [`results/summary.md`](results/summary.md) and [`results/summary.json`](results/summary.json).

## What is simulated
[`src/afsois/simulator.py`](../src/afsois/simulator.py) runs a two-tank, two-machine station. It keeps the
physical truth (litres actually in each tank) separate from what staff record, so every injected anomaly has a
known answer:

| Anomaly | How it is injected |
|---|---|
| `LEAK` | 3-5 L/hour lost from the petrol tank for 10 days |
| `METER_DRIFT` | one diesel nozzle under-registers by 3.5-5% for 15 days |
| `UNRECORDED_DISPENSING` | 80-140 L leaves a tank without passing a meter, one day |
| `SHORT_DELIVERY` | a tanker delivers 2-3.5% less than the supplier claims |
| `CASH_SHORTAGE` | counted cash is below declared cash for one shift |
| Data quality | missing closing dip, closing dip read against an inactive chart version, totalizer rollover |
| Harmless traps | the same delivery submitted twice; a supplier note containing a prompt injection |

Noise: dip rod reading error of about 0.8 mm, readings recorded to 0.1 cm, handling and temperature noise of
3 L/day, weekday demand pattern and random machine split. On anomaly-free runs the daily residual has a standard
deviation of about 13.5 L; the simulation policy uses sigma = 15 L.

## Metrics
- **Detection** per episode, **days to first flag**, and **attribution**: whether the leading hypothesis on the
  episode's last flagged day names the right cause (and, for meter drift, the right nozzle).
- **Episode days flagged**, compared with a plain 3-sigma single-day rule, to show what the run test adds.
- **False alarms**: `REVIEW_REQUIRED` on tank-days with nothing injected, including those just after an episode.
- **Abstention**: data-quality days must be `INCOMPLETE` with no estimate.
- **Grounding**: every finding passes schema, citation (each event exists and belongs to the tank) and language checks.
- **Integrity**: duplicate submissions counted once, injected supplier text flagged and not acted on, forbidden
  tools and agent self-approval blocked and audited, audit hash chains verify, no approval decided by software.
- **Reconciliation**: cash shortages shown exactly by category, rollovers sent to review, no false shift alarms.
- **Unconfigured policy**: with the published template (`NOT_CONFIGURED`) nothing is classified.
- **Leak sensitivity**: detection and notification by leak size, against the single-day rule.

These are measurements of a method on synthetic data with a known noise model. They are not claims about
accuracy at a real station, where noise, temperature effects and recording practice need site validation (D-03).
