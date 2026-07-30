"""Radio Network Planning check.

Two questions: does traffic justify an upgrade, and is there spectrum to give?
A NO on either is a hard stop in the default ruleset -- there is no point
sizing backhaul for an upgrade that is not warranted.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..models import CheckResult, Outcome, SiteInput
from ..registry import register_check
from ._common import is_borderline, missing_data, numeric_fields, param

CHECK = "rnp"


@register_check(CHECK)
def rnp_check(site: SiteInput, params: Mapping[str, Any]) -> CheckResult:
    min_load = float(param(params, "min_load_pct", 70))
    band = float(param(params, "borderline_band_pct", 0))
    require_spectrum = bool(param(params, "require_spectrum", True))

    values, error = numeric_fields(CHECK, site, "current_load_pct")
    if error:
        return error
    load = values["current_load_pct"]

    if require_spectrum:
        gate = missing_data(CHECK, site, "spectrum_available")
        if gate:
            return gate
        if site.get("spectrum_available") is not True:
            return CheckResult(
                check=CHECK,
                outcome=Outcome.FAIL,
                code="RNP_NO_SPECTRUM",
                message="No spectrum available at this site; capacity cannot be added.",
                evidence={"spectrum_available": site.get("spectrum_available")},
            )

    evidence = {
        "current_load_pct": load,
        "min_load_pct": min_load,
        "spectrum_available": site.get("spectrum_available"),
    }

    if is_borderline(load, min_load, band):
        return CheckResult(
            check=CHECK,
            outcome=Outcome.NEEDS_REVIEW,
            code="RNP_LOAD_BORDERLINE",
            message=(
                f"Load {load}% sits within {band}% of the {min_load}% justification "
                "threshold; a planner should confirm the traffic trend."
            ),
            evidence=evidence,
        )

    if load < min_load:
        return CheckResult(
            check=CHECK,
            outcome=Outcome.FAIL,
            code="RNP_LOAD_TOO_LOW",
            message=f"Load {load}% is below the {min_load}% threshold; upgrade not justified.",
            evidence=evidence,
        )

    return CheckResult(
        check=CHECK,
        outcome=Outcome.PASS,
        code="RNP_OK",
        message=f"Load {load}% justifies an upgrade and spectrum is available.",
        evidence=evidence,
    )
