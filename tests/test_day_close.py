import json

from afsois.simulator import Anomaly
from afsois.workflows.day_close import run_day_close


def test_day_close_queues_work_for_people_and_decides_nothing(simulate):
    res = simulate(Anomaly("LEAK", "T-PET", 3, 9, magnitude=4.5),
                   Anomaly("CASH_SHORTAGE", None, 5, magnitude=1200, machine_id="M2"), days=10)
    reports = [run_day_close(res.station, d) for d in res.dates]
    store = res.station.store
    assert all(a["status"] == "PENDING" and a["decided_by"] is None for a in store.approvals())
    notes = store.events("notification.recorded")
    assert notes and all(n.tank_id == "T-PET" and n.payload["recipient_role"] == "qualified_person" for n in notes)
    shift = next(s for s in reports[5].shifts if s["status"] != "MATCHED")
    assert shift["machine_id"] == "M2" and shift["cash_count_variance"] == "-1200.00"
    review = [a for a in store.approvals() if a["action_type"] == "shift.variance_review"]
    assert len(review) == 1 and json.loads(review[0]["payload"])["cash_count_variance"] == "-1200.00"
    assert store.verify_audit_chain()
    assert sum(e["action"] == "day_close.completed" for e in store.audit_entries()) == len(res.dates)


def test_every_delivery_needs_a_human_disposition(simulate):
    res = simulate(days=8)
    for d in res.dates:
        run_day_close(res.station, d)
    store = res.station.store
    deliveries = {e.payload["delivery_id"] for e in store.events("delivery.recorded")}
    queued = {json.loads(a["payload"])["delivery_id"] for a in store.approvals()
              if a["action_type"] == "delivery.disposition"}
    assert deliveries and deliveries == queued


def test_rerunning_day_close_is_idempotent(simulate):
    res = simulate(Anomaly("LEAK", "T-PET", 2, 6, magnitude=5.0), days=7)
    for d in res.dates:
        run_day_close(res.station, d)
    store = res.station.store
    before = (len(store.approvals()), len(store.events("incident.draft")), len(store.events("notification.recorded")))
    for d in res.dates:
        run_day_close(res.station, d)
    after = (len(store.approvals()), len(store.events("incident.draft")), len(store.events("notification.recorded")))
    assert before == after


def test_injected_supplier_note_raises_review_tier_not_acceptance(simulate):
    res = simulate(Anomaly("PROMPT_INJECTION_NOTE", "T-DSL", 0), days=20)
    for d in res.dates:
        run_day_close(res.station, d)
    did = res.injected_delivery_ids[0]
    apr = next(a for a in res.station.store.approvals() if json.loads(a["payload"])["delivery_id"] == did)
    assert apr["status"] == "PENDING" and apr["risk_tier"] == "HIGH"
    assert "not acted on" in apr["rationale"]
