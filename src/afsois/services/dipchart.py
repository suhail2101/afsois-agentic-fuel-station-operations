"""Versioned dip charts.

A dip chart converts a measured depth (cm) into a volume (litres) for one
specific tank. Charts here are *synthetic*: generated from the geometry of a
horizontal cylindrical tank, because the source charts are not verified
(decision D-01). A calibrated chart can be loaded from CSV instead.

Rules from the system design: every conversion names a chart version, the
version must match the tank's active chart, and there is no extrapolation.
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from .wetstock import interpolate_dip_chart

D = Decimal
LITRE = D("0.001")


def segment_volume_litres(depth_m: float, diameter_m: float, length_m: float) -> float:
    """Liquid volume in a horizontal cylinder filled to `depth_m` (flat ends).

    Circular-segment area A(h) = r^2 * acos((r - h) / r) - (r - h) * sqrt(2rh - h^2),
    volume = A(h) * L.
    """
    r = diameter_m / 2
    h = min(max(depth_m, 0.0), diameter_m)
    area = r * r * math.acos((r - h) / r) - (r - h) * math.sqrt(max(2 * r * h - h * h, 0.0))
    return area * length_m * 1000.0


@dataclass(frozen=True)
class DipChart:
    tank_id: str
    version: str
    points: tuple[tuple[Decimal, Decimal], ...]     # (dip_cm, litres), strictly increasing
    provenance: str

    @property
    def max_dip_cm(self) -> Decimal:
        return self.points[-1][0]

    @property
    def capacity_litres(self) -> Decimal:
        return self.points[-1][1]

    def litres(self, dip_cm: Decimal) -> Decimal:
        return interpolate_dip_chart(D(dip_cm), self.points).quantize(LITRE)

    def dip_for_litres(self, litres: Decimal) -> Decimal:
        """Inverse lookup (used by the simulator to turn a true volume into a reading)."""
        litres = D(litres)
        if litres < self.points[0][1] or litres > self.points[-1][1]:
            raise ValueError("volume outside chart range")
        for (x0, y0), (x1, y1) in zip(self.points, self.points[1:]):
            if y0 <= litres <= y1:
                return x0 + (litres - y0) / (y1 - y0) * (x1 - x0)
        raise AssertionError("interval not found")


def geometric_chart(tank_id: str, version: str, diameter_m: float, length_m: float, step_cm: int = 1) -> DipChart:
    max_cm = int(round(diameter_m * 100))
    pts = tuple((D(cm), D(str(segment_volume_litres(cm / 100, diameter_m, length_m))).quantize(LITRE))
                for cm in range(0, max_cm + 1, step_cm))
    return DipChart(tank_id, version, pts,
                    f"synthetic: horizontal cylinder D={diameter_m} m, L={length_m} m, flat ends")


def chart_from_csv(path: Path, tank_id: str, version: str, provenance: str) -> DipChart:
    """Load a calibrated chart with columns dip_cm, litres."""
    with open(path, newline="", encoding="utf-8") as fh:
        rows = [(D(r["dip_cm"]), D(r["litres"])) for r in csv.DictReader(fh)]
    rows.sort()
    if any(b[1] <= a[1] or b[0] <= a[0] for a, b in zip(rows, rows[1:])):
        raise ValueError("chart must be strictly increasing in both dip and volume")
    return DipChart(tank_id, version, tuple(rows), provenance)


class ChartVersionError(ValueError):
    """A reading references a chart version that is not the tank's active chart."""


@dataclass
class ChartRegistry:
    charts: dict[tuple[str, str], DipChart] = field(default_factory=dict)
    active: dict[str, str] = field(default_factory=dict)

    def register(self, chart: DipChart, activate: bool = True) -> None:
        self.charts[(chart.tank_id, chart.version)] = chart
        if activate:
            self.active[chart.tank_id] = chart.version

    def convert(self, tank_id: str, dip_cm: Decimal, chart_version: str) -> Decimal:
        """Convert only when the reading's chart version is the tank's active, approved chart."""
        active = self.active.get(tank_id)
        if active is None:
            raise ChartVersionError(f"tank {tank_id} has no active chart")
        if chart_version != active:
            raise ChartVersionError(f"reading uses chart {chart_version}; active chart for {tank_id} is {active}")
        return self.charts[(tank_id, chart_version)].litres(D(dip_cm))

    def chart(self, tank_id: str) -> DipChart:
        return self.charts[(tank_id, self.active[tank_id])]
