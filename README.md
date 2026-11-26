# AFSOIS — Agentic Fuel Station Operations & Intelligence System

**Portfolio project | Hybrid architecture | Synthetic data only | v0.3.0**

AFSOIS is an operations-intelligence system for retail fuel stations. It models two connected flows: physical fuel
movement (stock, receipts, meter-based sales and measured closing stock) and financial movement (sales value, cash
and digital allocations, credit, deposits and supplier obligations).

## Governing principle
**Deterministic services own operational truth. Agents coordinate tools and explain evidence. Humans retain authority
over consequential decisions.**

## What runs today
Version 0.3.0 adds a working core that runs end to end on a simulated station:

- **Deterministic core.** An append-only SQLite event store (updates and deletes blocked by triggers, corrections
  appended as reversals), idempotent ingestion, a SHA-256 hash-chained audit log, versioned tank dip charts built from
  horizontal-cylinder geometry with no extrapolation, wetstock and delivery verification, and shift reconciliation
  by payment channel with paisa-exact Decimal arithmetic.
- **Human approval queue.** Approvals bind the exact payload hash, expire, and can never be decided by the requester,
  by an agent or by a role other than owner or manager. A changed payload invalidates the approval.
- **Wetstock Investigator agent (A2).** Explains each tank-day's residual through a server-side tool gateway,
  ranks evidence-backed hypotheses (possible leak or seepage, meter drift on a named nozzle, delivery variance,
  unrecorded dispensing), cites every event it used, abstains on missing data and never states a cause as fact.
  [Specification](docs/agents/wetstock-investigator.md).
- **Day-close workflow.** Validate → calculate → investigate → draft incident → notify a qualified person or queue a
  human decision → audit. Every delivery disposition and shift variance goes to a person.
- **Simulator and evaluation.** A two-tank, two-machine station with labelled leaks, meter drift, short deliveries,
  unrecorded dispensing, cash shortages, data-quality faults, duplicate submissions and a prompt-injected supplier
  note; plus an evaluation harness.
- **Optional LLM narration** behind a validator, with a deterministic fallback. No language model is in the
  decision path.

## Results on synthetic data
From [`evals/results/summary.md`](evals/results/summary.md): 30 simulated stations × 60 days, 3,600 tank-days.

| | Result |
|---|---|
| Leaks (3-5 L/h), meter drift, short deliveries, unrecorded dispensing detected | 100% of episodes |
| Leading hypothesis correct at episode end | leak 96.7%, meter drift with the right nozzle 66.7%, others 100% |
| Meter-drift days flagged | 87.8%, against 55.6% for a plain 3-sigma single-day rule |
| 1 L/h leak (24 L/day, under 2 sigma of daily noise) | flagged in all 20 runs, median 3 days; single-day rule caught 35% |
| False `REVIEW_REQUIRED` on normal tank-days | 7 of 2,670 (0.3%) |
| Missing dip, inactive chart or meter rollover | 100% abstained, nothing estimated |
| Findings passing schema, citation and language checks | 100% |
| Forbidden tool calls and agent self-approval | 100% blocked and audited |
| Prompt-injected supplier note | flagged and not acted on in every run |

These numbers describe the method under the simulator's noise model. They are not real-station accuracy claims:
real thresholds stay `NOT_CONFIGURED` until a qualified person validates them (decision D-03).

## Quick start
```bash
python -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest -q                                  # 68 tests, including golden scenarios and property tests
python -m afsois demo                      # 60 simulated days, exceptions only
python -m afsois demo --show 2026-01-19 T-PET   # one full finding as JSON
python evals/run_evals.py                  # regenerate evals/results/
```

Optional narration: `pip install -e ".[llm]"`, set `ANTHROPIC_API_KEY`, then `python -m afsois demo --narrate`.

Sample output (seed 3):
```text
date        tank   truth                   status           residual L  leading hypothesis
2026-01-19  T-PET  LEAK                    REVIEW_REQUIRED     -99.396  POSSIBLE_LEAK_OR_SEEPAGE (HIGH)  -> notify qualified person
2026-01-21  T-DSL  METER_DRIFT             REVIEW_REQUIRED     -25.951  METER_DRIFT (HIGH)  -> notify qualified person
2026-02-17  T-PET  SHORT_DELIVERY          REVIEW_REQUIRED    -241.345  DELIVERY_VARIANCE (HIGH)
2026-02-22  T-PET  CHART_VERSION_MISMATCH  INCOMPLETE                -  CHART_VERSION_MISMATCH
```

## Implementation status
| Component | Status |
|---|---|
| Architecture, agent specs, workflows, data model, governance | Designed |
| Event store, idempotency, reversals, hash-chained audit, approval queue | Implemented (SQLite reference) |
| Dip-chart registry, wetstock, delivery verification, shift reconciliation | Implemented and tested |
| Tool gateway with A0/A1/A2 allowlists | Implemented and tested |
| Wetstock Investigator and day-close workflow | Implemented and evaluated on synthetic data |
| Synthetic station simulator and evaluation harness | Implemented |
| LLM narration | Optional, validated, deterministic fallback |
| HTTP API, authentication, RBAC for people, PostgreSQL | Design only |
| Delivery, Reconciliation, Procurement and Reporting agents | Design only |
| Dashboard and ML forecasting | Planned |
| Live hardware, POS, bank or supplier integration | Out of scope |

Do not describe design-only components as implemented.

## Architecture
```mermaid
flowchart LR
  EV[(Append-only events)] --> T[Tool gateway<br/>A0 / A1 / A2 allowlists]
  T --> S[Deterministic services<br/>dip charts, wetstock, delivery, payments]
  WF[Day-close workflow] --> AG[Wetstock Investigator<br/>A2: read, compute, draft]
  AG --> T
  WF --> N[Notification record<br/>qualified person]
  WF --> Q[Approval queue<br/>owner / manager only]
  AG --> D[Incident draft]
  T --> AU[(Hash-chained audit)]
  WF --> AU
  Q --> AU
```

## Repository layout
```text
src/afsois/
  store.py              event store, audit chain, approval queue (SQLite)
  services/             dip charts, meter, wetstock, delivery and shift reconciliation
  tools.py              typed tools and the permission gateway
  agents/               Wetstock Investigator, finding schema, language guard, optional narrator
  workflows/day_close.py
  simulator.py          labelled synthetic station
evals/                  evaluation harness and results
tests/                  unit, golden-scenario and property tests
docs/                   architecture, agents, workflows, product, governance
examples/synthetic/     fixtures, template policy (NOT_CONFIGURED) and simulation policy
```

## Documentation
- [System architecture](docs/architecture/system-design.md) and [agent architecture](docs/architecture/agent-architecture.md)
- [Agent catalogue](docs/agents/agent-catalogue.md) and [Wetstock Investigator specification](docs/agents/wetstock-investigator.md)
- [Operational workflows](docs/workflows/)
- [Data model, API contracts, decision register and roadmap](docs/product/)
- [Security, safety, privacy and evaluation](docs/governance/)
- [Evaluation method](evals/README.md) and [results](evals/results/summary.md)
- [LinkedIn and resume material](docs/portfolio/linkedin-and-resume.md)
- [System design PDF](deliverables/AFSOIS_System_Design_v2.pdf) and [Word document](deliverables/AFSOIS_System_Design_v2.docx)

## Safety and scope
No AI control of dispensers, PLCs, tank probes, CCTV, fire systems or emergency shutdown equipment: the system has
no tool that could do it. No autonomous bank transfers, vendor payments, refunds, credit issuance or ledger
corrections. Agent permissions are enforced server-side, not by prompts. A possible leak is notify-and-record only.
All public examples and simulated data are fabricated.

## Source note
The design was informed by user-provided station-operations and multi-agent design notes covering meter readings,
dip-chart use, delivery verification, wetstock, shift handovers, cash/credit reconciliation and procurement.
Conflicting or incomplete source rules are recorded as open decisions rather than silently assumed. The public
repository contains no original operational records; tank sizes and charts in the simulator are synthetic.
