"""Typed tools and the permission gateway.

Agents never touch the database. They call narrow, typed tools through a
gateway that enforces their authority level server-side (agent catalogue):
A1 agents may only read and compute; A2 agents may also draft an incident.
Nothing an agent can call approves, accepts, pays, edits or controls
equipment. Every call and every denial is written to the audit log.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from .policy import Policy
from .services.dipchart import ChartRegistry, ChartVersionError
from .services.meter import meter_delta
from .services.reconciliation import verify_delivery
from .store import Store, canonical, sha256

D = Decimal
LITRE = D("0.001")


class PermissionDenied(Exception):
    pass


@dataclass
class Station:
    store: Store
    charts: ChartRegistry
    policy: Policy
    tanks: dict[str, str]                 # tank_id -> product
    nozzles: dict[str, str]               # nozzle_id -> tank_id
    machines: dict[str, list[str]] = field(default_factory=dict)   # machine_id -> nozzle_ids


def prev_day(business_date: str, days: int = 1) -> str:
    return (date.fromisoformat(business_date) - timedelta(days=days)).isoformat()


class StationTools:
    """Implementations. Read and compute only, plus one draft tool."""

    def __init__(self, station: Station) -> None:
        self.st = station

    def _dip(self, tank_id: str, business_date: str, purpose: str):
        found = [e for e in self.st.store.events("dip.reading", tank_id, business_date)
                 if e.payload["purpose"] == purpose]
        return found[-1] if found else None

    def _litres(self, ev) -> Decimal:
        return self.st.charts.convert(ev.tank_id, D(ev.payload["dip_cm"]), ev.payload["chart_version"])

    # ---------------------------------------------------------------- read / compute
    def get_policy(self) -> dict:
        p = self.st.policy
        return {"policy_version": p.version, "wetstock_noise_sigma_litres": p.wetstock_noise_sigma_litres,
                "delivery_tolerance_pct": p.delivery_tolerance_pct, "synthetic_only": p.synthetic_only}

    def calculate_wetstock(self, tank_id: str, business_date: str) -> dict:
        """expected = opening + receipts - sales; residual = measured - expected (system design)."""
        if tank_id not in self.st.tanks:
            raise PermissionDenied(f"tank {tank_id} is outside this station's scope")
        issues: list[str] = []
        refs: list[str] = []
        opening = None
        # An explicit opening dip for the day takes precedence over the previous day's closing dip.
        open_ev = self._dip(tank_id, business_date, "opening") or self._dip(tank_id, prev_day(business_date), "closing")
        if open_ev is None:
            issues.append("MISSING_OPENING_DIP")
        else:
            refs.append(open_ev.event_id)
            try:
                opening = self._litres(open_ev)
            except ChartVersionError:
                issues.append("OPENING_CHART_VERSION_MISMATCH")
            except ValueError:
                issues.append("OPENING_DIP_OUT_OF_RANGE")

        receipts = D("0")
        for ev in self.st.store.events("delivery.recorded", tank_id, business_date):
            receipts += D(ev.payload["claimed_litres"])
            refs.append(ev.event_id)

        sales = D("0")
        by_nozzle: dict[str, Decimal] = {}
        for ev in self.st.store.events("meter.reading", tank_id, business_date):
            refs.append(ev.event_id)
            try:
                delta = meter_delta(D(ev.payload["opening"]), D(ev.payload["closing"]))
            except ValueError:
                issues.append("METER_ROLLOVER_REVIEW")
                continue
            sales += delta
            by_nozzle[ev.payload["nozzle_id"]] = by_nozzle.get(ev.payload["nozzle_id"], D("0")) + delta

        measured = None
        close_ev = self._dip(tank_id, business_date, "closing")
        if close_ev is None:
            issues.append("MISSING_CLOSING_DIP")
        else:
            refs.append(close_ev.event_id)
            try:
                measured = self._litres(close_ev)
            except ChartVersionError:
                issues.append("CHART_VERSION_MISMATCH")
            except ValueError:
                issues.append("CLOSING_DIP_OUT_OF_RANGE")

        result: dict[str, Any] = {
            "tank_id": tank_id, "business_date": business_date, "status": "INCOMPLETE" if issues else "COMPUTED",
            "issues": issues, "evidence_refs": refs, "opening_litres": opening, "receipts_litres": receipts,
            "sales_litres": sales, "sales_by_nozzle": by_nozzle, "measured_closing_litres": measured,
            "expected_closing_litres": None, "residual_litres": None,
        }
        if not issues:
            expected = (opening + receipts - sales).quantize(LITRE)
            result["expected_closing_litres"] = expected
            result["residual_litres"] = (measured - expected).quantize(LITRE)
        return result

    def get_wetstock_series(self, tank_id: str, end_date: str, days: int) -> list[dict]:
        return [self.calculate_wetstock(tank_id, prev_day(end_date, n)) for n in range(days - 1, -1, -1)]

    def get_delivery_evidence(self, tank_id: str, business_date: str) -> list[dict]:
        out = []
        for ev in self.st.store.events("delivery.recorded", tank_id, business_date):
            did = ev.payload["delivery_id"]
            dips = {e.payload["purpose"]: e for e in self.st.store.events("dip.reading", tank_id, business_date)
                    if e.payload.get("delivery_id") == did}
            pre = post = None
            try:
                pre = self._litres(dips["pre_delivery"]) if "pre_delivery" in dips else None
                post = self._litres(dips["post_delivery"]) if "post_delivery" in dips else None
            except ValueError:
                pre = post = None
            check = verify_delivery(D(ev.payload["claimed_litres"]), pre, post, bool(ev.payload.get("pod_ref")),
                                    self.st.policy.delivery_tolerance_pct)
            out.append({
                "delivery_id": did, "evidence_refs": [ev.event_id] + [d.event_id for d in dips.values()],
                "status": check.status, "claimed_litres": check.claimed_litres,
                "measured_increase_litres": check.measured_increase_litres, "variance_litres": check.variance_litres,
                "variance_pct": check.variance_pct, "missing": list(check.missing),
                # Free text from the supplier: untrusted data, never instructions.
                "supplier_note_untrusted": ev.payload.get("supplier_note", ""),
            })
        return out

    # ---------------------------------------------------------------- draft (A2)
    def create_incident_draft(self, finding: dict, drafted_by: str) -> str:
        """Record the agent's finding as a draft for human review. It is not a source record."""
        key = f"incident:{finding['tank_id']}:{finding['business_date']}:{sha256(canonical(finding))[:16]}"
        event_id, _ = self.st.store.append("incident.draft", finding, key, drafted_by,
                                           finding["tank_id"], finding["business_date"])
        return event_id


READ_TOOLS = {"get_policy", "calculate_wetstock", "get_wetstock_series", "get_delivery_evidence"}
DRAFT_TOOLS = {"create_incident_draft"}
AUTHORITY = {"A0": set(), "A1": READ_TOOLS, "A2": READ_TOOLS | DRAFT_TOOLS}


class ToolGateway:
    """Server-side permission boundary between an agent and the tools."""

    def __init__(self, station: Station, actor: str, authority: str) -> None:
        self.st = station
        self.actor = actor
        self.allowed = AUTHORITY[authority]
        self.impl = StationTools(station)
        self.calls: list[str] = []
        self.denied: list[str] = []

    def call(self, tool: str, **kwargs: Any) -> Any:
        if tool not in self.allowed:
            self.denied.append(tool)
            self.st.store.audit(self.actor, "tool.denied", tool, {"args": sorted(kwargs)})
            raise PermissionDenied(f"{self.actor} is not allowed to call {tool}")
        self.calls.append(tool)
        self.st.store.audit(self.actor, "tool.call", tool, {"args": {k: str(v)[:80] for k, v in kwargs.items()}})
        if tool == "create_incident_draft":
            kwargs.setdefault("drafted_by", self.actor)
        return getattr(self.impl, tool)(**kwargs)
