"""Day-close workflow (deterministic orchestration; the only agent step is the investigator).

validate -> calculate -> investigate -> draft incident -> notify / request human decision -> audit

The workflow can queue work for people. It cannot decide that work: every
delivery disposition and every shift variance goes to the approval queue,
where only an owner or manager, never the requester or an agent, can decide.
Re-running a day close is safe: every write is idempotent.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from decimal import Decimal

from ..agents.wetstock_investigator import WetstockInvestigator
from ..services.reconciliation import reconcile_shift
from ..tools import Station

ACTOR = "workflow:day_close"


@dataclass
class DayCloseReport:
    business_date: str
    findings: dict[str, dict] = field(default_factory=dict)          # tank_id -> finding
    incident_drafts: list[str] = field(default_factory=list)
    notifications: list[str] = field(default_factory=list)
    approvals_requested: list[str] = field(default_factory=list)
    shifts: list[dict] = field(default_factory=list)
    duration_ms: float = 0.0


def _plain(value):
    return str(value) if isinstance(value, Decimal) else value


def run_day_close(station: Station, business_date: str,
                  investigator: WetstockInvestigator | None = None) -> DayCloseReport:
    t0 = time.perf_counter()
    store, policy = station.store, station.policy
    inv = investigator or WetstockInvestigator(station)
    report = DayCloseReport(business_date)

    for tank_id in sorted(station.tanks):
        finding = inv.investigate(tank_id, business_date)
        report.findings[tank_id] = finding
        if finding["status"] in ("REVIEW_REQUIRED", "INCOMPLETE"):
            report.incident_drafts.append(inv.draft_incident(finding))

        if finding["escalation"]:
            # Notify and record only (D-09). No equipment action exists in this system.
            nid, _ = store.append("notification.recorded", {
                "kind": finding["escalation"]["type"], "risk_tier": finding["escalation"]["risk_tier"],
                "tank_id": tank_id, "business_date": business_date, "reason": finding["escalation"]["reason"],
                "evidence_refs": finding["evidence_refs"], "recipient_role": "qualified_person",
            }, f"notify:{tank_id}:{business_date}", ACTOR, tank_id, business_date)
            report.notifications.append(nid)

        for d in finding["facts"]["deliveries"]:
            proposed = "ACCEPT_AS_MEASURED" if d["status"] == "WITHIN_TOLERANCE" else "HOLD_FOR_REVIEW"
            payload = {"delivery_id": d["delivery_id"], "tank_id": tank_id, "proposed_disposition": proposed,
                       "verification_status": d["status"], "claimed_litres": d["claimed_litres"],
                       "measured_increase_litres": d["measured_increase_litres"],
                       "variance_litres": d["variance_litres"], "variance_pct": d["variance_pct"]}
            flagged = [u for u in finding["untrusted_content"] if u["delivery_id"] == d["delivery_id"]]
            rationale = f"Delivery verification {d['status']}; a person must record the disposition."
            if flagged:
                rationale += " Supplier note contains instructions and was not acted on."
            report.approvals_requested.append(store.request_approval(
                "delivery.disposition", payload, ACTOR, rationale, d["evidence_refs"], policy.version,
                "HIGH" if proposed == "HOLD_FOR_REVIEW" or flagged else "MEDIUM",
                idempotency_key=f"approval:delivery:{d['delivery_id']}"))

    for ev in store.events("shift.payments", business_date=business_date):
        p = ev.payload
        rec = reconcile_shift(p["lines"], p["payments"], p.get("counted_cash"), policy.payment_rounding_tolerance)
        row = {"machine_id": p["machine_id"], "shift_id": p["shift_id"], "status": rec.status,
               "expected_value": _plain(rec.expected_value), "recorded_total": _plain(rec.recorded_total),
               "variance": _plain(rec.variance), "cash_count_variance": _plain(rec.cash_count_variance),
               "by_channel": rec.by_channel, "errors": list(rec.errors), "evidence_refs": [ev.event_id]}
        report.shifts.append(row)
        if rec.status != "MATCHED":
            report.approvals_requested.append(store.request_approval(
                "shift.variance_review", {k: v for k, v in row.items() if k != "evidence_refs"}, ACTOR,
                f"Shift reconciliation {rec.status}: shown by category; nothing transferred or written off.",
                [ev.event_id], policy.version, "HIGH",
                idempotency_key=f"approval:shift:{p['machine_id']}:{p['shift_id']}"))

    report.duration_ms = (time.perf_counter() - t0) * 1000
    store.audit(ACTOR, "day_close.completed", business_date, {
        "statuses": {t: f["status"] for t, f in report.findings.items()},
        "incident_drafts": len(report.incident_drafts), "notifications": len(report.notifications),
        "approvals_requested": len(report.approvals_requested)})
    return report
