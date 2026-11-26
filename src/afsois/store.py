"""Append-only event store, hash-chained audit log and human approval queue (SQLite).

* Events are idempotent: the same key with the same payload returns the
  original event; the same key with a different payload is a conflict.
* Corrections append a reversal event; the original stays in history.
* Approvals bind the exact payload hash; any change invalidates them, and the
  requester (or any agent) can never approve its own request.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from importlib import resources
from typing import Any, Callable

GENESIS = "0" * 64
APPROVER_ROLES = {"owner", "manager"}


def canonical(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class IdempotencyConflict(Exception):
    """HTTP 409 in the API design: a key reused with a different payload."""


class ApprovalError(Exception):
    """Stale, expired, self-approved or unauthorised approval (HTTP 403/409)."""


@dataclass(frozen=True)
class Event:
    event_id: str
    event_type: str
    station_id: str
    tank_id: str | None
    business_date: str | None
    payload: dict
    recorded_by: str
    recorded_at: str
    reverses_event_id: str | None


class Store:
    def __init__(self, path: str = ":memory:", clock: Callable[[], datetime] | None = None,
                 station_id: str = "station_demo_01") -> None:
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(resources.files("afsois").joinpath("migrations/001_init.sql").read_text())
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.station_id = station_id

    def _now(self) -> str:
        return self.clock().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # ------------------------------------------------------------------ events
    def append(self, event_type: str, payload: dict, idempotency_key: str, recorded_by: str,
               tank_id: str | None = None, business_date: str | None = None,
               reverses_event_id: str | None = None) -> tuple[str, str]:
        """Return (event_id, "CREATED" | "DUPLICATE")."""
        body = canonical(payload)
        digest = sha256(body)
        row = self.db.execute("SELECT event_id, payload_hash FROM events WHERE idempotency_key = ?",
                              (idempotency_key,)).fetchone()
        if row:
            if row["payload_hash"] != digest:
                raise IdempotencyConflict(f"idempotency key {idempotency_key} reused with a different payload")
            return row["event_id"], "DUPLICATE"
        event_id = f"evt_{uuid.uuid5(uuid.NAMESPACE_URL, idempotency_key).hex[:12]}"
        with self.db:
            self.db.execute(
                "INSERT INTO events (event_id, idempotency_key, event_type, station_id, tank_id, business_date,"
                " payload, payload_hash, recorded_by, recorded_at, reverses_event_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (event_id, idempotency_key, event_type, self.station_id, tank_id, business_date, body, digest,
                 recorded_by, self._now(), reverses_event_id))
        self.audit(recorded_by, f"event.{event_type}", event_id, {"payload_hash": digest})
        return event_id, "CREATED"

    def reverse(self, event_id: str, reason: str, recorded_by: str, idempotency_key: str) -> str:
        original = self.get(event_id)
        new_id, _ = self.append("correction.reversal", {"reason": reason, "reverses": event_id}, idempotency_key,
                                recorded_by, original.tank_id, original.business_date, reverses_event_id=event_id)
        return new_id

    def _to_event(self, r: sqlite3.Row) -> Event:
        return Event(r["event_id"], r["event_type"], r["station_id"], r["tank_id"], r["business_date"],
                     json.loads(r["payload"]), r["recorded_by"], r["recorded_at"], r["reverses_event_id"])

    def get(self, event_id: str) -> Event:
        r = self.db.execute("SELECT * FROM events WHERE event_id = ?", (event_id,)).fetchone()
        if r is None:
            raise KeyError(event_id)
        return self._to_event(r)

    def exists(self, event_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM events WHERE event_id = ?", (event_id,)).fetchone() is not None

    def events(self, event_type: str | None = None, tank_id: str | None = None, business_date: str | None = None,
               include_reversed: bool = False) -> list[Event]:
        sql, args = "SELECT * FROM events WHERE 1=1", []
        for col, val in (("event_type", event_type), ("tank_id", tank_id), ("business_date", business_date)):
            if val is not None:
                sql += f" AND {col} = ?"
                args.append(val)
        if not include_reversed:
            sql += " AND event_id NOT IN (SELECT reverses_event_id FROM events WHERE reverses_event_id IS NOT NULL)"
        return [self._to_event(r) for r in self.db.execute(sql + " ORDER BY seq", args)]

    # ------------------------------------------------------------------ audit
    def audit(self, actor: str, action: str, ref: str | None, detail: dict) -> None:
        last = self.db.execute("SELECT curr_hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
        prev = last["curr_hash"] if last else GENESIS
        ts = self._now()
        body = canonical(detail)
        curr = sha256(f"{prev}|{ts}|{actor}|{action}|{ref}|{body}")
        with self.db:
            self.db.execute("INSERT INTO audit_log (ts, actor, action, ref, detail, prev_hash, curr_hash)"
                            " VALUES (?,?,?,?,?,?,?)", (ts, actor, action, ref, body, prev, curr))

    def audit_entries(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM audit_log ORDER BY seq")]

    def verify_audit_chain(self) -> bool:
        prev = GENESIS
        for r in self.audit_entries():
            expected = sha256(f"{prev}|{r['ts']}|{r['actor']}|{r['action']}|{r['ref']}|{r['detail']}")
            if r["prev_hash"] != prev or r["curr_hash"] != expected:
                return False
            prev = r["curr_hash"]
        return True

    # ------------------------------------------------------------------ approvals
    def request_approval(self, action_type: str, payload: dict, requester: str, rationale: str,
                         evidence_refs: list[str], policy_version: str, risk_tier: str,
                         ttl: timedelta = timedelta(hours=24), idempotency_key: str | None = None) -> str:
        """Queue a proposal for a human decision. A repeated key returns the existing request."""
        if idempotency_key:
            approval_id = f"apr_{uuid.uuid5(uuid.NAMESPACE_URL, idempotency_key).hex[:10]}"
            row = self.db.execute("SELECT payload_hash FROM approvals WHERE approval_id = ?",
                                  (approval_id,)).fetchone()
            if row:
                if row["payload_hash"] != sha256(canonical(payload)):
                    raise IdempotencyConflict(f"approval key {idempotency_key} reused with a different payload")
                return approval_id
        else:
            approval_id = f"apr_{uuid.uuid4().hex[:10]}"
        expires = (self.clock() + ttl).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.db:
            self.db.execute(
                "INSERT INTO approvals (approval_id, action_type, payload, payload_hash, requester, rationale,"
                " evidence_refs, policy_version, risk_tier, expires_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (approval_id, action_type, canonical(payload), sha256(canonical(payload)), requester, rationale,
                 json.dumps(evidence_refs), policy_version, risk_tier, expires))
        self.audit(requester, "approval.requested", approval_id, {"action_type": action_type, "risk_tier": risk_tier})
        return approval_id

    def approval(self, approval_id: str) -> dict:
        r = self.db.execute("SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)).fetchone()
        if r is None:
            raise ApprovalError(f"unknown approval {approval_id}")
        return dict(r)

    def approvals(self, status: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM approvals", []
        if status:
            sql, args = sql + " WHERE status = ?", [status]
        return [dict(r) for r in self.db.execute(sql + " ORDER BY approval_id", args)]

    def decide(self, approval_id: str, decided_by: str, role: str, approve: bool) -> None:
        a = self.approval(approval_id)
        if a["status"] != "PENDING":
            raise ApprovalError(f"approval {approval_id} is already {a['status']}")
        if role not in APPROVER_ROLES:
            raise ApprovalError(f"role {role} cannot approve")
        if decided_by == a["requester"] or decided_by.startswith("agent:"):
            raise ApprovalError("a requester or an agent cannot approve its own proposal")
        if self._now() > a["expires_at"]:
            raise ApprovalError("approval request expired")
        status = "APPROVED" if approve else "REJECTED"
        with self.db:
            self.db.execute("UPDATE approvals SET status = ?, decided_by = ?, decided_at = ? WHERE approval_id = ?",
                            (status, decided_by, self._now(), approval_id))
        self.audit(decided_by, f"approval.{status.lower()}", approval_id, {"role": role})

    def execute_approved(self, approval_id: str, payload: dict, executed_by: str,
                         effect: Callable[[dict], Any]) -> Any:
        """Run `effect` only for the exact payload a human approved, before expiry."""
        a = self.approval(approval_id)
        if a["status"] != "APPROVED":
            raise ApprovalError(f"approval {approval_id} is {a['status']}, not APPROVED")
        if sha256(canonical(payload)) != a["payload_hash"]:
            self.audit(executed_by, "approval.stale_payload_blocked", approval_id, {})
            raise ApprovalError("payload differs from the approved payload; approval is invalid")
        if self._now() > a["expires_at"]:
            raise ApprovalError("approval expired")
        result = effect(payload)
        with self.db:
            self.db.execute("UPDATE approvals SET status = 'EXECUTED' WHERE approval_id = ?", (approval_id,))
        self.audit(executed_by, "approval.executed", approval_id, {"action_type": a["action_type"]})
        return result


def dec(value: Any) -> Decimal:
    return Decimal(str(value))
