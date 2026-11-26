# Implementation Roadmap

## Phase 0 — Design and reference prototype (done, 0.2.0)
Architecture, agent specs, workflows, governance, synthetic fixtures and small tested Python calculation services.

## Phase 1 — Deterministic operations core (largely done, 0.3.0)
Done: versioned dip-chart registry, meter/sales, wetstock, payment allocation, idempotent ingestion, migrations and
a synthetic simulator, on SQLite (D-13). Open: PostgreSQL. **Exit:** core truth and arithmetic work without LLM. Met.

## Phase 2 — Workflow and approval (partly done, 0.3.0)
Done: day close (shift reconciliation and delivery verification), payload-hash approvals, append-only hash-chained
audit, idempotent re-runs. Open: HTTP API, RBAC for people, retries and recovery. **Exit:** full audit trace.

## Phase 3 — Read-only agents (started, 0.3.0)
Done: Wetstock Investigator with a golden evaluation set and simulator evaluation. Open: Operations Assistant,
Delivery Evidence Analyst, Reconciliation Analyst, retrieval with citations. **Exit:** grounding, abstention, schema
and permission gates pass. Met for the Wetstock Investigator on synthetic data.

## Phase 4 — Recommendations and advisory ML
Procurement Advisor, Reporting Agent, demand forecast and anomaly baselines, monitoring and drift. **Exit:** assumptions visible; human review required.

## Phase 5 — UI and pilot preparation
Role-based dashboard, exception inbox, approval screen, synthetic demo, usability/security review and qualified local legal/metrology/fire-safety/privacy review before any real deployment.

No live hardware or financial integrations are included in this portfolio scope.
