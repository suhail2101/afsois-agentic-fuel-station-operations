from decimal import Decimal as D

from hypothesis import given, settings
from hypothesis import strategies as st

from afsois.services.dipchart import geometric_chart
from afsois.services.reconciliation import reconcile_shift, verify_delivery
from afsois.store import Store

CHART = geometric_chart("T", "v1", 2.0, 4.775)
money = st.decimals(min_value=0, max_value=100_000, places=2, allow_nan=False, allow_infinity=False)
litres = st.decimals(min_value=0, max_value=15_000, places=3, allow_nan=False, allow_infinity=False)


DIP = st.decimals(min_value=0, max_value=D("199.9"), places=1)


@given(DIP, DIP)
def test_chart_is_monotonic(a, b):
    if a < b:
        assert CHART.litres(a) < CHART.litres(b)


@given(st.decimals(min_value=D("0.5"), max_value=D("199.5"), places=1))
def test_chart_round_trip(dip):
    assert abs(CHART.dip_for_litres(CHART.litres(dip)) - dip) < D("0.01")


@given(litres, litres, st.decimals(min_value=1, max_value=12_000, places=3))
def test_delivery_variance_sign_convention(pre, post, claimed):
    c = verify_delivery(claimed, pre, post, True, D("0.5"))
    assert c.variance_litres == (post - pre - claimed).quantize(D("0.001"))


@settings(max_examples=60)
@given(st.decimals(min_value=0, max_value=50_000, places=2), st.decimals(min_value=0, max_value=3_000, places=2),
       st.dictionaries(st.sampled_from(["cash", "upi", "card", "credit"]), money, min_size=1))
def test_shift_variance_is_recorded_minus_expected(opening, sold, payments):
    line = {"opening": str(opening), "closing": str(opening + sold), "unit_price": "101.25"}
    rec = reconcile_shift([line], {k: str(v) for k, v in payments.items()})
    assert rec.variance == rec.recorded_total - rec.expected_value
    assert (rec.status == "MATCHED") == (rec.variance == 0)


@settings(max_examples=40)
@given(st.dictionaries(st.text(min_size=1, max_size=5), st.integers(), max_size=4), st.integers(1, 4))
def test_repeated_submission_is_one_event(payload, repeats):
    store = Store()
    ids = {store.append("x", payload, "same-key", "tester")[0] for _ in range(repeats)}
    assert len(ids) == 1 and len(store.events("x")) == 1
