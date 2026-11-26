"""Versioned policy.

Thresholds are never hardcoded in services or agents. A threshold left as
NOT_CONFIGURED means the related check reports numbers but does not classify
them (decision D-03: no universal allowable-loss figure).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

NOT_CONFIGURED = "NOT_CONFIGURED"


def _dec(value) -> Decimal | None:
    if value is None or value == NOT_CONFIGURED:
        return None
    return Decimal(str(value))


@dataclass(frozen=True)
class Policy:
    version: str
    currency: str
    # Wetstock: expected day-to-day measurement noise (one standard deviation, litres).
    # Used to judge whether a residual or a run of residuals is distinguishable from noise.
    wetstock_noise_sigma_litres: Decimal | None
    delivery_tolerance_pct: Decimal | None
    payment_rounding_tolerance: Decimal
    synthetic_only: bool

    @property
    def wetstock_configured(self) -> bool:
        return self.wetstock_noise_sigma_litres is not None


def from_dict(data: dict) -> Policy:
    m = data.get("measurement", {})
    d = data.get("delivery", {})
    f = data.get("finance", {})
    return Policy(
        version=data["policy_version"],
        currency=data.get("currency", "INR"),
        wetstock_noise_sigma_litres=_dec(m.get("wetstock_noise_sigma_litres", m.get("loss_tolerance", NOT_CONFIGURED))),
        delivery_tolerance_pct=_dec(d.get("variance_tolerance_pct", NOT_CONFIGURED)),
        payment_rounding_tolerance=_dec(f.get("payment_rounding_tolerance", "0.00")) or Decimal("0.00"),
        synthetic_only=bool(data.get("synthetic_only", False)),
    )


def load(path: str | Path) -> Policy:
    import yaml   # only needed when reading policy files

    return from_dict(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
