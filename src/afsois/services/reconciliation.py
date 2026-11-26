"""Delivery verification and shift payment reconciliation.

Both services calculate and classify only. Neither accepts a delivery,
releases a payment, transfers money or edits a ledger: those need a human
decision recorded through the approval service.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .meter import meter_delta, sales_value

D = Decimal
PAISA = D("0.01")
ZERO_TOLERANCE = D("0.00")
LITRE = D("0.001")


class InvalidAmount(ValueError):
    """Currency amount with more precision than the currency allows, or negative."""


def as_money(value: str | Decimal, field_name: str) -> Decimal:
    amount = D(str(value))
    if amount < 0:
        raise InvalidAmount(f"{field_name}: amount must be non-negative")
    if amount != amount.quantize(PAISA):
        raise InvalidAmount(f"{field_name}: {value} has more than 2 decimal places")
    return amount


# --------------------------------------------------------------------------- delivery


@dataclass(frozen=True)
class DeliveryCheck:
    status: str                       # INCOMPLETE | WITHIN_TOLERANCE | REVIEW_REQUIRED | UNASSESSED
    claimed_litres: Decimal
    measured_increase_litres: Decimal | None
    variance_litres: Decimal | None   # measured increase - claimed (negative = short)
    variance_pct: Decimal | None
    missing: tuple[str, ...] = ()
    note: str = ""


def verify_delivery(claimed_litres: Decimal, pre_litres: Decimal | None, post_litres: Decimal | None,
                    has_pod: bool, tolerance_pct: Decimal | None) -> DeliveryCheck:
    """`delivery_variance = measured_tank_increase - supplier_claimed_litres` (system design).

    `tolerance_pct` comes from versioned policy; None means not configured, so the
    variance is reported but not classified. A within-tolerance result still
    needs a human disposition: nothing here accepts the delivery.
    """
    claimed = D(claimed_litres)
    missing = tuple(name for name, ok in [("pre_dip", pre_litres is not None), ("post_dip", post_litres is not None),
                                          ("proof_of_delivery", has_pod)] if not ok)
    if pre_litres is None or post_litres is None:
        return DeliveryCheck("INCOMPLETE", claimed, None, None, None, missing, "measurement missing; not estimated")
    increase = (D(post_litres) - D(pre_litres)).quantize(LITRE)
    variance = (increase - claimed).quantize(LITRE)
    pct = (variance / claimed * 100).quantize(D("0.01")) if claimed else None
    if missing:
        return DeliveryCheck("INCOMPLETE", claimed, increase, variance, pct, missing, "evidence missing")
    if tolerance_pct is None:
        return DeliveryCheck("UNASSESSED", claimed, increase, variance, pct, (), "tolerance not configured")
    status = "WITHIN_TOLERANCE" if abs(pct) <= tolerance_pct else "REVIEW_REQUIRED"
    return DeliveryCheck(status, claimed, increase, variance, pct)


# --------------------------------------------------------------------------- shift payments


@dataclass(frozen=True)
class ShiftReconciliation:
    status: str                          # MATCHED | REVIEW_REQUIRED | INVALID_INPUT | ROLLOVER_REVIEW
    litres: Decimal | None
    expected_value: Decimal | None
    recorded_total: Decimal | None
    variance: Decimal | None             # recorded - expected (negative = short)
    by_channel: dict[str, str] = field(default_factory=dict)
    cash_count_variance: Decimal | None = None
    errors: tuple[str, ...] = ()


def reconcile_shift(lines: list[dict], payments: dict[str, str], counted_cash: str | None = None,
                    rounding_tolerance: Decimal = ZERO_TOLERANCE) -> ShiftReconciliation:
    """Compare validated meter sales value with recorded payment allocations, by channel.

    `lines` holds one entry per nozzle: {"opening", "closing", "unit_price"}. Shows the
    difference by category; never transfers, refunds or writes off.
    """
    errors: list[str] = []
    litres = D("0")
    expected = D("0")
    for i, line in enumerate(lines):
        try:
            delta = meter_delta(D(str(line["opening"])), D(str(line["closing"])))
        except ValueError as exc:
            status = "ROLLOVER_REVIEW" if "rollover" in str(exc) else "INVALID_INPUT"
            return ShiftReconciliation(status, None, None, None, None, errors=(f"line {i}: {exc}",))
        try:
            price = as_money(line["unit_price"], f"line {i} unit_price")
        except InvalidAmount as exc:
            errors.append(str(exc))
            continue
        litres += delta
        expected += sales_value(delta, price)
    channels: dict[str, Decimal] = {}
    for name, amount in payments.items():
        try:
            channels[name] = as_money(amount, name)
        except InvalidAmount as exc:
            errors.append(str(exc))
    if errors:
        return ShiftReconciliation("INVALID_INPUT", litres, None, None, None, errors=tuple(errors))
    expected = expected.quantize(PAISA)
    recorded = sum(channels.values(), D("0"))
    variance = (recorded - expected).quantize(PAISA)
    cash_var = None
    if counted_cash is not None:
        cash_var = (as_money(counted_cash, "counted_cash") - channels.get("cash", D("0"))).quantize(PAISA)
    ok = abs(variance) <= rounding_tolerance and (cash_var is None or cash_var == 0)
    return ShiftReconciliation("MATCHED" if ok else "REVIEW_REQUIRED", litres, expected, recorded, variance,
                               {k: f"{v:.2f}" for k, v in channels.items()}, cash_var)
