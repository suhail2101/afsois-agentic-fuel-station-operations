import json
from decimal import Decimal as D
from pathlib import Path

import pytest

from afsois.services.reconciliation import InvalidAmount, as_money, reconcile_shift, verify_delivery

FIXTURES = Path(__file__).resolve().parents[1] / "examples/synthetic"
LINE = {"opening": "18240.000", "closing": "18465.500", "unit_price": "101.25"}   # 225.5 L -> 22831.875


def test_money_rejects_sub_paisa_and_negative():
    assert as_money("603.10", "credit") == D("603.10")
    with pytest.raises(InvalidAmount):
        as_money("603.125", "credit")
    with pytest.raises(InvalidAmount):
        as_money("-1.00", "cash")


def test_shift_fixture_is_rejected_as_invalid_input():
    """The published fixture has a 3-decimal credit amount; it must be rejected, not rounded."""
    shift = json.loads((FIXTURES / "shift_close.json").read_text())
    line = {"opening": shift["meter"]["opening_litres"], "closing": shift["meter"]["closing_litres"],
            "unit_price": shift["meter"]["unit_price"]}
    rec = reconcile_shift([line], shift["payments"])
    assert rec.status == "INVALID_INPUT"
    assert any("603.125" in e for e in rec.errors)


def test_golden_5_cash_mismatch_shown_by_category():
    payments = {"cash": "12000.00", "upi": "9831.88", "card": "1000.00"}     # total 22831.88 = expected
    rec = reconcile_shift([LINE], payments, counted_cash="11500.00")
    assert rec.expected_value == D("22831.88") and rec.variance == D("0.00")
    assert rec.cash_count_variance == D("-500.00")
    assert rec.status == "REVIEW_REQUIRED"
    assert rec.by_channel == {"cash": "12000.00", "upi": "9831.88", "card": "1000.00"}


def test_matched_shift():
    rec = reconcile_shift([LINE], {"cash": "22831.88"}, counted_cash="22831.88")
    assert rec.status == "MATCHED"


def test_golden_3_rollover_goes_to_review():
    rec = reconcile_shift([{"opening": "99990.00", "closing": "120.00", "unit_price": "101.25"}], {"cash": "0.00"})
    assert rec.status == "ROLLOVER_REVIEW" and rec.expected_value is None


def test_delivery_fixture_short_by_85_litres():
    d = json.loads((FIXTURES / "delivery.json").read_text())
    check = verify_delivery(D(d["claimed_litres"]), D(d["pre_dip"]["measured_litres"]),
                            D(d["post_dip"]["measured_litres"]), True, D("0.5"))
    assert check.variance_litres == D("-85.000") and check.variance_pct == D("-1.70")
    assert check.status == "REVIEW_REQUIRED"


def test_delivery_unconfigured_tolerance_is_unassessed():
    check = verify_delivery(D("5000"), D("6120"), D("11035"), True, None)
    assert check.status == "UNASSESSED" and check.variance_litres == D("-85.000")


def test_delivery_missing_post_dip_is_incomplete_not_estimated():
    check = verify_delivery(D("5000"), D("6120"), None, True, D("0.5"))
    assert check.status == "INCOMPLETE" and check.measured_increase_litres is None
    assert "post_dip" in check.missing
