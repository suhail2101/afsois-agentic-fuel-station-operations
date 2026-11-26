# Changelog

## 0.3.0 — Deterministic core, Wetstock Investigator and evaluation
- Append-only SQLite event store with idempotency keys (same key and payload returns the original; a changed
  payload is a conflict), reversal events for corrections and database triggers that block updates and deletes.
- SHA-256 hash-chained audit log with chain verification.
- Human approval queue bound to the payload hash, with expiry, owner/manager roles, no self-approval and no agent
  approval; a changed payload invalidates the approval. Idempotent approval requests.
- Versioned dip-chart registry built from horizontal-cylinder geometry; inactive chart versions are refused and
  readings are never extrapolated.
- Delivery verification and shift reconciliation by payment channel; amounts with sub-paisa precision are rejected.
  The published `shift_close.json` fixture (credit `603.125`) is now rejected as invalid input.
- Tool gateway with A0/A1/A2 allowlists; every call and denial is audited.
- Wetstock Investigator agent: abstains on missing data, does not classify without a configured noise figure,
  explains residuals with ranked, cited hypotheses, flags prompt-injected supplier notes and escalates a possible
  leak as notify-and-record only.
- Day-close workflow that drafts incidents, records notifications and queues every delivery disposition and shift
  variance for a person. Re-running it is idempotent.
- Synthetic station simulator with labelled anomalies, evaluation harness with a leak-sensitivity sweep, and
  results in `evals/results/`.
- Optional LLM narration behind a validator, with a deterministic fallback.
- `python -m afsois demo` command, 61 new tests (golden scenarios and property tests), ruff, CI running tests and
  the evaluation's hard invariants.
- Decisions D-11 to D-14.

## 0.2.0 — Design and reference prototype
Refined hybrid architecture, bounded agent catalogue, workflows, data model, API outline, governance, evaluation, synthetic fixtures, tested reference calculations and portfolio copy.
