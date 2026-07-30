"""Unit tests for individual checks -- each check in isolation, no engine."""

from __future__ import annotations

import pytest

from site_upgrade.checks.civil_works import civil_works_check
from site_upgrade.checks.power import power_check
from site_upgrade.checks.rnp import rnp_check
from site_upgrade.checks.transmission import transmission_check
from site_upgrade.models import Outcome, SiteInput


def site(**attrs) -> SiteInput:
    return SiteInput.from_dict({"site_id": "S1", "site_type": "rooftop", **attrs})


# --- RNP -------------------------------------------------------------------

class TestRnp:
    params = {"min_load_pct": 70, "require_spectrum": True, "borderline_band_pct": 5}

    def test_passes_when_load_high_and_spectrum_available(self):
        r = rnp_check(site(current_load_pct=92, spectrum_available=True), self.params)
        assert r.outcome is Outcome.PASS
        assert r.code == "RNP_OK"

    def test_fails_without_spectrum_even_at_high_load(self):
        r = rnp_check(site(current_load_pct=99, spectrum_available=False), self.params)
        assert r.outcome is Outcome.FAIL
        assert r.code == "RNP_NO_SPECTRUM"

    def test_fails_when_load_does_not_justify_upgrade(self):
        r = rnp_check(site(current_load_pct=40, spectrum_available=True), self.params)
        assert r.outcome is Outcome.FAIL
        assert r.code == "RNP_LOAD_TOO_LOW"

    @pytest.mark.parametrize("load", [67.5, 70, 72.5])
    def test_borderline_load_goes_to_review(self, load):
        r = rnp_check(site(current_load_pct=load, spectrum_available=True), self.params)
        assert r.outcome is Outcome.NEEDS_REVIEW
        assert r.code == "RNP_LOAD_BORDERLINE"

    def test_missing_load_goes_to_review(self):
        r = rnp_check(site(spectrum_available=True), self.params)
        assert r.outcome is Outcome.NEEDS_REVIEW
        assert r.evidence["missing_fields"] == ["current_load_pct"]

    def test_non_numeric_load_goes_to_review(self):
        r = rnp_check(site(current_load_pct="high", spectrum_available=True), self.params)
        assert r.outcome is Outcome.NEEDS_REVIEW
        assert r.code == "RNP_NON_NUMERIC"

    def test_spectrum_ignored_when_not_required(self):
        params = {**self.params, "require_spectrum": False}
        r = rnp_check(site(current_load_pct=92, spectrum_available=False), params)
        assert r.outcome is Outcome.PASS


# --- Transmission ----------------------------------------------------------

class TestTransmission:
    params = {"min_spare_capacity_pct": 20, "borderline_band_pct": 5}

    def test_passes_with_enough_spare_capacity(self):
        r = transmission_check(
            site(backhaul_capacity_mbps=900, backhaul_required_mbps=600), self.params
        )
        assert r.outcome is Outcome.PASS

    def test_fails_and_proposes_a_prerequisite(self):
        r = transmission_check(
            site(backhaul_capacity_mbps=450, backhaul_required_mbps=600), self.params
        )
        assert r.outcome is Outcome.FAIL
        assert r.evidence["shortfall_mbps"] == 270.0
        assert "720.0" in r.prerequisite

    def test_spare_margin_is_enforced_not_just_raw_capacity(self):
        # 620 covers the raw 600 requirement but not the +20% margin (720).
        r = transmission_check(
            site(backhaul_capacity_mbps=620, backhaul_required_mbps=600), self.params
        )
        assert r.outcome is Outcome.FAIL

    def test_borderline_capacity_goes_to_review(self):
        r = transmission_check(
            site(backhaul_capacity_mbps=710, backhaul_required_mbps=600), self.params
        )
        assert r.outcome is Outcome.NEEDS_REVIEW

    def test_missing_capacity_goes_to_review(self):
        r = transmission_check(site(backhaul_required_mbps=600), self.params)
        assert r.outcome is Outcome.NEEDS_REVIEW
        assert "backhaul_capacity_mbps" in r.evidence["missing_fields"]


# --- Power -----------------------------------------------------------------

class TestPower:
    params = {"safety_margin_pct": 15, "borderline_band_pct": 5}

    def test_passes_with_ample_headroom(self):
        r = power_check(site(power_headroom_kw=5.0, power_required_kw=2.8), self.params)
        assert r.outcome is Outcome.PASS

    def test_fails_when_headroom_is_clearly_short(self):
        r = power_check(site(power_headroom_kw=1.0, power_required_kw=2.8), self.params)
        assert r.outcome is Outcome.FAIL
        assert r.evidence["deficit_kw"] == pytest.approx(2.22, abs=0.01)

    def test_sample_record_is_borderline_not_a_silent_pass(self):
        # 3.2 kW vs 2.8 * 1.15 = 3.22 kW -- too close to call automatically.
        r = power_check(site(power_headroom_kw=3.2, power_required_kw=2.8), self.params)
        assert r.outcome is Outcome.NEEDS_REVIEW
        assert r.code == "POWER_HEADROOM_BORDERLINE"

    def test_borderline_band_can_be_disabled(self):
        r = power_check(
            site(power_headroom_kw=3.2, power_required_kw=2.8),
            {**self.params, "borderline_band_pct": 0},
        )
        assert r.outcome is Outcome.FAIL


# --- Civil works -----------------------------------------------------------

class TestCivilWorks:
    params = {"cabinet_footprint_sqm": 1.5}

    def test_not_applicable_when_no_new_cabinet(self):
        r = civil_works_check(site(new_cabinet_required=False), self.params)
        assert r.outcome is Outcome.PASS
        assert r.code == "CIVIL_NOT_APPLICABLE"

    def test_fails_when_floor_space_too_small(self):
        r = civil_works_check(
            site(new_cabinet_required=True, available_floor_space_sqm=0.4), self.params
        )
        assert r.outcome is Outcome.FAIL
        assert "1.1" in r.prerequisite

    def test_passes_when_space_is_sufficient(self):
        r = civil_works_check(
            site(new_cabinet_required=True, available_floor_space_sqm=4.0), self.params
        )
        assert r.outcome is Outcome.PASS

    def test_unknown_cabinet_requirement_goes_to_review(self):
        r = civil_works_check(site(), self.params)
        assert r.outcome is Outcome.NEEDS_REVIEW
