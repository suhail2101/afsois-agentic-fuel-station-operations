# LinkedIn and Resume Copy

## LinkedIn project entry
**AFSOIS — Agentic Fuel Station Operations & Intelligence System | Independent project**

Designed and built a hybrid agentic-AI system for fuel-station operations: wetstock monitoring, delivery
verification, meter and payment reconciliation, with human approval for every consequential decision. The working
core (Python, SQLite) has an append-only event store with idempotent ingestion and reversal-only corrections, a
hash-chained audit log, versioned tank dip charts, Decimal-exact reconciliation and an approval queue that binds the
exact payload and blocks self-approval. A Wetstock Investigator agent works only through a server-side tool gateway:
it explains each tank's daily stock residual with ranked, cited hypotheses (possible leak, meter drift on a named
nozzle, short delivery, unrecorded dispensing), abstains when data is missing and escalates a possible leak as
notify-and-record only. I built a labelled station simulator and an evaluation harness to measure it.

On 3,600 simulated tank-days: every injected leak, meter drift, short delivery and unrecorded-dispensing episode was
flagged; a 1 L/hour leak (under two standard deviations of daily noise) was flagged in a median of 3 days, where a
single-day threshold caught 35%; 0.3% false alarms; 100% abstention on missing or mismatched data; every finding
passed schema, citation and language checks; every forbidden tool call was blocked and audited.

**Technology:** Python, SQLite, Decimal arithmetic, least-squares hypothesis tests, pytest and Hypothesis, ruff,
GitHub Actions; optional LLM narration (Anthropic API) behind a validator. FastAPI, PostgreSQL and RBAC remain in
the design.

**Status:** Working prototype on synthetic data; not deployed at a station.

## Resume bullets
- Built AFSOIS, an agentic-AI operations system for fuel stations in Python: append-only event store, hash-chained
  audit log and a payload-bound human approval queue; no AI path to money movement or equipment.
- Developed a Wetstock Investigator agent that ranks cited hypotheses for stock variances through a permissioned
  tool gateway; on 3,600 simulated tank-days it flagged every injected anomaly episode with 0.3% false alarms and
  detected a 1 L/h leak in a median of 3 days.
- Wrote a labelled station simulator and evaluation harness (detection, attribution, abstention, citation validity,
  prompt-injection and permission probes) and 68 tests, run in CI.

## Product / AI systems emphasis
- Translated operational workflows into a system design defining product scope, roles, exception handling, agent
  boundaries, approval flows and a phased roadmap, then built the first phase and measured it.
- Kept operational truth in deterministic services; the agent explains evidence and a language model is optional,
  validated and outside the decision path.
- Enforced least-privilege tools server-side, grounded every output in event IDs, treated supplier text as untrusted
  data and excluded AI control of safety-critical hardware or financial transfers.

## LinkedIn post
I have been building AFSOIS, an independent project on how agentic AI can support fuel-station operations without
becoming the source of truth.

The hard part is not the model. It is keeping physical stock, meter readings, deliveries and cash in agreement, and
being honest when they do not. So the core is deterministic: an append-only event store, versioned dip charts,
exact arithmetic and a human approval queue. The Wetstock Investigator agent sits on top. It can read and compute
through a permissioned gateway, explain a stock variance with cited hypotheses and draft an incident. It cannot
approve, pay, edit a record or touch equipment, and it never calls a variance theft or a confirmed leak.

To test it, I wrote a simulator with labelled leaks, meter drift, short deliveries and data faults. Over 3,600
simulated tank-days it flagged every anomaly episode with 0.3% false alarms, and a slow 1 L/hour leak in a median of
3 days. Telling meter drift from a slow leak is still the weak spot: about two times in three.

The principle: **AI should help investigate and explain operational exceptions; verified services and accountable
people stay in control.** Synthetic data only; feedback welcome.

## Interview explanation
"I started with the operational workflow rather than adding agents everywhere. Stock and money calculations are
deterministic services on an append-only store, so every number can be traced and replayed. The agent's job is the
part that needs judgement: looking at a run of residuals and saying whether it looks more like a constant loss, a
meter mis-registering on one nozzle, or a short delivery, with the evidence and a confidence. I tested that on a
simulator where I know the truth, compared it with a simple threshold rule, and measured where it fails. The agent
has no tool that moves money or controls equipment, and approvals bind the exact payload, so even a compromised
prompt cannot approve anything."
