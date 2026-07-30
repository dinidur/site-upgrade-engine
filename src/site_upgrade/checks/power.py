"""Power check.

Available headroom must cover the new equipment's draw plus a safety margin.
Power is a hard stop by default: energising equipment the supply cannot carry
is a safety and outage risk, not something to flag and continue.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..models import CheckResult, Outcome, SiteInput
from ..registry import register_check
from ._common import is_borderline, numeric_fields, param

CHECK = "power"


@register_check(CHECK)
def power_check(site: SiteInput, params: Mapping[str, Any]) -> CheckResult:
    margin_pct = float(param(params, "safety_margin_pct", 15))
    band = float(param(params, "borderline_band_pct", 0))

    values, error = numeric_fields(CHECK, site, "power_headroom_kw", "power_required_kw")
    if error:
        return error

    headroom = values["power_headroom_kw"]
    required = values["power_required_kw"]
    needed = required * (1 + margin_pct / 100.0)
    deficit = round(needed - headroom, 3)

    evidence = {
        "power_headroom_kw": headroom,
        "power_required_kw": required,
        "safety_margin_pct": margin_pct,
        "power_needed_kw": round(needed, 3),
        "deficit_kw": max(deficit, 0.0),
    }

    if is_borderline(headroom, needed, band):
        return CheckResult(
            check=CHECK,
            outcome=Outcome.NEEDS_REVIEW,
            code="POWER_HEADROOM_BORDERLINE",
            message=(
                f"Power headroom {headroom} kW is within {band}% of the "
                f"{needed:.2f} kW requirement; an energy engineer should confirm."
            ),
            evidence=evidence,
        )

    if headroom < needed:
        return CheckResult(
            check=CHECK,
            outcome=Outcome.FAIL,
            code="POWER_INSUFFICIENT_HEADROOM",
            message=(
                f"Power headroom {headroom} kW is below the {needed:.2f} kW needed "
                f"({required} kW + {margin_pct}% margin); short by {deficit:.2f} kW."
            ),
            evidence=evidence,
            prerequisite=f"Power upgrade of at least {deficit:.2f} kW at the site.",
        )

    return CheckResult(
        check=CHECK,
        outcome=Outcome.PASS,
        code="POWER_OK",
        message=f"Power headroom {headroom} kW covers the {needed:.2f} kW needed.",
        evidence=evidence,
    )
