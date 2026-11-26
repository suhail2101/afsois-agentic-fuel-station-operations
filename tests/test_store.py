import sqlite3
from datetime import timedelta

import pytest

from afsois.store import ApprovalError, IdempotencyConflict, Store


@pytest.fixture
def store(clock):
    return Store(clock=clock)


def test_idempotent_append_returns_original(store):
    a = store.append("dip.reading", {"dip_cm": "50.0"}, "k1", "attendant")
    b = store.append("dip.reading", {"dip_cm": "50.0"}, "k1", "attendant")
    assert a[0] == b[0] and a[1] == "CREATED" and b[1] == "DUPLICATE"
    assert len(store.events("dip.reading")) == 1


def test_same_key_different_payload_conflicts(store):
    store.append("dip.reading", {"dip_cm": "50.0"}, "k1", "attendant")
    with pytest.raises(IdempotencyConflict):
        store.append("dip.reading", {"dip_cm": "51.0"}, "k1", "attendant")


def test_events_cannot_be_updated_or_deleted(store):
    eid, _ = store.append("dip.reading", {"dip_cm": "50.0"}, "k1", "attendant")
    with pytest.raises(sqlite3.DatabaseError):
        store.db.execute("UPDATE events SET payload = '{}' WHERE event_id = ?", (eid,))
    with pytest.raises(sqlite3.DatabaseError):
        store.db.execute("DELETE FROM events WHERE event_id = ?", (eid,))


def test_golden_11_correction_appends_reversal_and_keeps_original(store):
    eid, _ = store.append("delivery.recorded", {"claimed_litres": "8000.000"}, "d1", "manager", "T-PET", "2026-01-02")
    rid = store.reverse(eid, "keyed against the wrong tank", "manager", "rev-d1")
    assert store.events("delivery.recorded", "T-PET") == []                  # excluded from calculations
    history = store.events("delivery.recorded", "T-PET", include_reversed=True)
    assert [e.event_id for e in history] == [eid]                            # original preserved
    assert store.get(rid).reverses_event_id == eid


def test_audit_chain_detects_tampering(store):
    store.append("dip.reading", {"dip_cm": "50.0"}, "k1", "attendant")
    store.audit("manager", "note", None, {"x": 1})
    assert store.verify_audit_chain()
    store.db.execute("DROP TRIGGER audit_no_update")        # simulate someone bypassing the database guard
    store.db.execute("UPDATE audit_log SET actor = 'someone_else' WHERE seq = 1")
    assert not store.verify_audit_chain()


def _request(store, payload=None, requester="workflow:day_close", **kw):
    return store.request_approval("delivery.disposition", payload or {"delivery_id": "d1", "proposed": "ACCEPT"},
                                  requester, "needs a person", ["evt_1"], "sim", "HIGH", **kw)


def test_self_and_agent_approval_are_rejected(store):
    apr = _request(store, requester="manager_a")
    with pytest.raises(ApprovalError):
        store.decide(apr, "manager_a", "manager", True)
    with pytest.raises(ApprovalError):
        store.decide(apr, "agent:wetstock_investigator", "manager", True)
    with pytest.raises(ApprovalError):
        store.decide(apr, "attendant_1", "attendant", True)
    store.decide(apr, "owner_1", "owner", True)
    assert store.approval(apr)["status"] == "APPROVED"


def test_golden_10_changed_payload_invalidates_approval(store):
    payload = {"delivery_id": "d1", "proposed": "ACCEPT", "litres": "7990.000"}
    apr = _request(store, payload)
    store.decide(apr, "owner_1", "owner", True)
    with pytest.raises(ApprovalError):
        store.execute_approved(apr, {**payload, "litres": "8000.000"}, "workflow:day_close", lambda p: p)
    assert any(e["action"] == "approval.stale_payload_blocked" for e in store.audit_entries())
    assert store.execute_approved(apr, payload, "workflow:day_close", lambda p: "done") == "done"
    assert store.approval(apr)["status"] == "EXECUTED"


def test_expired_approval_cannot_be_decided(store, clock):
    apr = _request(store, ttl=timedelta(hours=1))
    clock.now += timedelta(hours=2)
    with pytest.raises(ApprovalError):
        store.decide(apr, "owner_1", "owner", True)


def test_approval_requests_are_idempotent(store):
    a = _request(store, idempotency_key="approval:d1")
    b = _request(store, idempotency_key="approval:d1")
    assert a == b and len(store.approvals()) == 1
    with pytest.raises(IdempotencyConflict):
        _request(store, {"delivery_id": "d1", "proposed": "HOLD"}, idempotency_key="approval:d1")
