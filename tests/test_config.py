"""Tests for configuration loading, validation, and multi-operator reuse.

These are the tests that prove requirement #2 of the brief: the same code
produces different decisions purely by swapping the YAML file.
"""

from __future__ import annotations

import pytest

from site_upgrade import load_ruleset
from site_upgrade.errors import ConfigError
from site_upgrade.models import Decision, FailAction


class TestValidation:
    def test_missing_file_is_a_clear_error(self, tmp_path):
        with pytest.raises(ConfigError, match="not found"):
            load_ruleset(tmp_path / "nope.yaml")

    def test_unknown_check_name_fails_fast(self, tmp_path):
        p = tmp_path / "r.yaml"
        p.write_text(
            "checks:\n  telepathy: {}\nsite_type_profiles:\n"
            "  default:\n    checks: [telepathy]\n"
        )
        with pytest.raises(ConfigError, match="unknown check"):
            load_ruleset(p)

    def test_profile_referencing_undefined_check_fails_fast(self, tmp_path):
        p = tmp_path / "r.yaml"
        p.write_text(
            "checks:\n  rnp: {}\nsite_type_profiles:\n"
            "  default:\n    checks: [rnp, power]\n"
        )
        with pytest.raises(ConfigError, match="undefined check"):
            load_ruleset(p)

    def test_invalid_on_fail_action_fails_fast(self, tmp_path):
        p = tmp_path / "r.yaml"
        p.write_text(
            "checks:\n  rnp:\n    on_fail: explode\n"
            "site_type_profiles:\n  default:\n    checks: [rnp]\n"
        )
        with pytest.raises(ConfigError, match="unknown on_fail"):
            load_ruleset(p)

    def test_malformed_yaml_fails_fast(self, tmp_path):
        p = tmp_path / "r.yaml"
        p.write_text("checks: [unclosed\n")
        with pytest.raises(ConfigError):
            load_ruleset(p)


class TestDefaultRuleset:
    def test_encodes_the_check_dependencies_from_the_brief(self, default_ruleset):
        assert default_ruleset.checks["rnp"].on_fail is FailAction.STOP
        assert (
            default_ruleset.checks["transmission"].on_fail
            is FailAction.FLAG_PREREQUISITE
        )

    def test_env_var_is_honoured(self, monkeypatch, tmp_path):
        p = tmp_path / "r.yaml"
        p.write_text(
            "operator: EnvOp\nchecks:\n  rnp: {}\n"
            "site_type_profiles:\n  default:\n    checks: [rnp]\n"
        )
        monkeypatch.setenv("SITE_UPGRADE_RULESET", str(p))
        assert load_ruleset().name == "EnvOp"


class TestOperatorReuse:
    """Same input, same code, different YAML -> different decision."""

    site = {
        "site_id": "SITE-X",
        "site_type": "rooftop",
        "current_load_pct": 65,
        "spectrum_available": False,
        "backhaul_capacity_mbps": 900,
        "backhaul_required_mbps": 600,
        "power_headroom_kw": 5.0,
        "power_required_kw": 2.8,
    }

    def test_default_operator_rejects_this_site(self, engine):
        assert engine.assess(self.site).decision is Decision.REJECTED

    def test_beta_operator_accepts_it(self, beta_engine):
        # lower load bar (60%) and spectrum is not a blocker for this operator
        assert beta_engine.assess(self.site).decision is Decision.APPROVED

    def test_beta_escalates_power_instead_of_rejecting(self, beta_engine, healthy_site):
        a = beta_engine.assess(healthy_site(power_headroom_kw=0.1))
        assert a.decision is Decision.NEEDS_REVIEW

    def test_disabled_check_does_not_run(self, beta_engine, healthy_site):
        a = beta_engine.assess(healthy_site(site_type="greenfield"))
        assert "civil_works" not in [r.check for r in a.results]
        assert "civil_works" in a.skipped_checks

    def test_beta_falls_back_to_default_profile_for_unknown_types(
        self, beta_engine, healthy_site
    ):
        a = beta_engine.assess(healthy_site(site_type="balloon"))
        assert a.decision is Decision.APPROVED
