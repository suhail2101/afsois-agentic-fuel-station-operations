from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def sim_policy():
    from afsois.policy import load
    return load(ROOT / "examples/synthetic/policy-simulation.yaml")


@pytest.fixture(scope="session")
def template_policy():
    from afsois.policy import load
    return load(ROOT / "examples/synthetic/policy.yaml")


@pytest.fixture
def simulate(sim_policy):
    """simulate(*anomalies, days=12, seed=1, policy=None) -> SimResult"""
    from afsois.simulator import Simulator

    def run(*anomalies, days: int = 12, seed: int = 1, policy=None):
        return Simulator(policy or sim_policy, seed=seed, days=days, anomalies=list(anomalies)).run()
    return run


class Clock:
    def __init__(self):
        self.now = datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()
