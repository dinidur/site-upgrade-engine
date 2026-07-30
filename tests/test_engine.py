"""Integration tests: how the engine combines check outcomes."""

from __future__ import annotations

import pytest

from site_upgrade import DecisionEngine
from site_upgrade.errors import InvalidSiteError
from site_upgrade.models import Decision, Outcome


class TestHappyPath:
    def test_all_checks_pass_gives_approved(self, engine, healthy_site):
        a = engine.assess(healthy_site())
        assert a.decision is Decision.APPROVED
        assert a.prerequisites == []
        assert [r.outcome for r in a.results] == [Outcome.PASS] * 3

    def test_result_is_serialisable_and_auditable(self, engine, healthy_site):
        d = engine.assess(healthy_site()).to_dict()
        assert d["decision"] == "APPROVED"
        assert d["ruleset"].startswith("Default Telecom")
        assert all("evidence" in c for c in d["checks"])


class TestShortCircuit:
    def test_rnp_failure_stops_the_process_immediately(self, engine, healthy_site):
        a = engine.assess(healthy_site(spectrum_available=False))
        assert a.decision is Decision.REJECTED
        assert [r.check for r in a.results] == ["rnp"]
        assert a.skipped_checks == ["transmission", "power"]

    def test_power_failure_stops_but_earlier_checks_are_recorded(
        self, engine, healthy_site
    ):
        a = engine.assess(healthy_site(power_headroom_kw=0.5))
        assert a.decision is Decision.REJECTED
        assert [r.check for r in a.results] == ["rnp", "transmission", "power"]


class TestPrerequisites:
    def test_transmission_failure_continues_with_a_flagged_prerequisite(
        self, engine, healthy_site
    ):
        a = engine.assess(healthy_site(backhaul_capacity_mbps=450))
        assert a.decision is Decision.APPROVED
        assert len(a.prerequisites) == 1
        assert "Backhaul upgrade" in a.prerequisites[0]
        # the process continued: power was still evaluated
        assert any(r.check == "power" for r in a.results)

    def test_brief_sample_record_lands_in_review_with_a_prerequisite(self, engine):
        a = engine.assess(
            {
                "site_id": "SITE-1042",
                "site_type": "rooftop",
                "current_load_pct": 92,
                "spectrum_available": True,
                "backhaul_capacity_mbps": 450,
                "backhaul_required_mbps": 600,
                "power_headroom_kw": 3.2,
                "power_required_kw": 2.8,
            }
        )
        assert a.decision is Decision.NEEDS_REVIEW
        assert a.prerequisites  # backhaul still flagged
        assert len(a.reasons) == 2


class TestPrecedence:
    def test_rejection_is_never_masked_by_a_later_pass(self, engine, healthy_site):
        a = engine.assess(healthy_site(current_load_pct=10))
        assert a.decision is Decision.REJECTED

    def test_review_wins_over_approved(self, engine, healthy_site):
        payload = healthy_site()
        del payload["power_headroom_kw"]
        a = engine.assess(payload)
        assert a.decision is Decision.NEEDS_REVIEW

    def test_reject_wins_over_review(self, engine, healthy_site):
        # borderline RNP (review) followed by a fatal power shortfall
        a = engine.assess(healthy_site(current_load_pct=70, power_headroom_kw=0.1))
        assert a.decision is Decision.REJECTED


class TestSiteTypeProfiles:
    def test_civil_works_runs_only_for_configured_site_types(
        self, engine, healthy_site
    ):
        rooftop = engine.assess(healthy_site(site_type="rooftop"))
        greenfield = engine.assess(
            healthy_site(site_type="greenfield", new_cabinet_required=False)
        )
        assert "civil_works" not in [r.check for r in rooftop.results]
        assert "civil_works" in [r.check for r in greenfield.results]

    def test_site_type_is_case_insensitive(self, engine, healthy_site):
        assert engine.assess(healthy_site(site_type="ROOFTOP")).decision is Decision.APPROVED

    def test_unknown_site_type_goes_to_review_not_a_crash(self, engine, healthy_site):
        a = engine.assess(healthy_site(site_type="balloon"))
        assert a.decision is Decision.NEEDS_REVIEW
        assert a.results[0].code == "UNKNOWN_SITE_TYPE"


class TestInputHandling:
    def test_missing_site_id_is_rejected_loudly(self, engine):
        with pytest.raises(InvalidSiteError):
            engine.assess({"site_type": "rooftop"})

    def test_unknown_future_fields_are_tolerated(self, engine, healthy_site):
        a = engine.assess(healthy_site(fibre_ring_id="RING-9", planned_5g_carriers=3))
        assert a.decision is Decision.APPROVED

    def test_all_data_missing_gives_review_not_approval(self, engine):
        a = engine.assess({"site_id": "S", "site_type": "rooftop"})
        assert a.decision is Decision.NEEDS_REVIEW

    def test_assess_many(self, engine, healthy_site):
        out = engine.assess_many([healthy_site(), healthy_site(spectrum_available=False)])
        assert [a.decision for a in out] == [Decision.APPROVED, Decision.REJECTED]


class TestCheckIsolation:
    def test_a_crashing_check_routes_to_review_rather_than_approving(
        self, engine, healthy_site, monkeypatch
    ):
        import site_upgrade.engine as engine_module

        original = engine_module.get_check

        def boom(name):
            if name != "power":
                return original(name)

            def _fn(site, params):
                raise RuntimeError("upstream system down")

            return _fn

        monkeypatch.setattr(engine_module, "get_check", boom)
        a = DecisionEngine(engine.ruleset).assess(healthy_site())
        assert a.decision is Decision.NEEDS_REVIEW
        assert a.results[-1].code == "POWER_CHECK_ERROR"
