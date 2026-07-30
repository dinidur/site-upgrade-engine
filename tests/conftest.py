from __future__ import annotations

from pathlib import Path

import pytest

from site_upgrade import DecisionEngine, load_ruleset

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"


@pytest.fixture(scope="session")
def default_ruleset():
    return load_ruleset(CONFIG_DIR / "operator_default.yaml")


@pytest.fixture(scope="session")
def beta_ruleset():
    return load_ruleset(CONFIG_DIR / "operator_beta.yaml")


@pytest.fixture
def engine(default_ruleset):
    return DecisionEngine(default_ruleset)


@pytest.fixture
def beta_engine(beta_ruleset):
    return DecisionEngine(beta_ruleset)


@pytest.fixture
def healthy_site():
    """A site that passes every default check comfortably."""

    def _make(**overrides):
        base = {
            "site_id": "SITE-TEST",
            "site_type": "rooftop",
            "current_load_pct": 88,
            "spectrum_available": True,
            "backhaul_capacity_mbps": 900,
            "backhaul_required_mbps": 600,
            "power_headroom_kw": 5.0,
            "power_required_kw": 2.8,
        }
        base.update(overrides)
        return base

    return _make
