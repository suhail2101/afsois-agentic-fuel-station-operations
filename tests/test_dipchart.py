import math
from decimal import Decimal as D

import pytest

from afsois.services.dipchart import ChartRegistry, ChartVersionError, geometric_chart, segment_volume_litres


def test_full_cylinder_matches_pi_r2_l():
    assert segment_volume_litres(2.0, 2.0, 4.775) == pytest.approx(math.pi * 1.0 * 4.775 * 1000)


def test_half_full_is_half_volume():
    chart = geometric_chart("T", "v1", 2.0, 4.775)
    assert float(chart.litres(D("100"))) == pytest.approx(float(chart.capacity_litres) / 2, rel=1e-4)


def test_chart_is_strictly_increasing():
    chart = geometric_chart("T", "v1", 2.2, 5.262)
    vols = [v for _, v in chart.points]
    assert all(b > a for a, b in zip(vols, vols[1:]))


def test_inverse_round_trip():
    chart = geometric_chart("T", "v1", 2.0, 4.775)
    for dip in ("12.3", "100.0", "187.4"):
        assert float(chart.dip_for_litres(chart.litres(D(dip)))) == pytest.approx(float(dip), abs=0.01)


def test_no_extrapolation_beyond_chart():
    chart = geometric_chart("T", "v1", 2.0, 4.775)
    with pytest.raises(ValueError):
        chart.litres(chart.max_dip_cm + 1)


def test_inactive_chart_version_is_refused():
    reg = ChartRegistry()
    reg.register(geometric_chart("T", "v0", 1.98, 4.775), activate=False)
    reg.register(geometric_chart("T", "v1", 2.0, 4.775))
    assert reg.convert("T", D("50"), "v1") > 0
    with pytest.raises(ChartVersionError):
        reg.convert("T", D("50"), "v0")
