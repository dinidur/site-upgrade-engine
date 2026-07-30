"""Transmission (backhaul) check.

Asks whether the link can carry the upgraded capacity *plus* a configured
spare margin. A shortfall is not fatal by default: the brief says the process
may continue with a backhaul upgrade flagged as a prerequisite, so this check
is configured with `on_fail: flag_prerequisite`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..models import CheckResult, Outcome, SiteInput
from ..registry import register_check
from ._common import is_borderline, numeric_fields, param

CHECK = "transmission"


@register_check(CHECK)
def transmission_check(site: SiteInput, params: Mapping[str, Any]) -> CheckResult:
    spare_pct = float(param(params, "min_spare_capacity_pct", 20))
    band = float(param(params, "borderline_band_pct", 0))

    values, error = numeric_fields(
        CHECK, site, "backhaul_capacity_mbps", "backhaul_required_mbps"
    )
    if error:
        return error

    capacity = values["backhaul_capacity_mbps"]
    required = values["backhaul_required_mbps"]
    needed = required * (1 + spare_pct / 100.0)
    shortfall = round(needed - capacity, 3)

    evidence = {
        "backhaul_capacity_mbps": capacity,
        "backhaul_required_mbps": required,
        "min_spare_capacity_pct": spare_pct,
        "capacity_needed_mbps": round(needed, 3),
        "shortfall_mbps": max(shortfall, 0.0),
    }

    if is_borderline(capacity, needed, band):
        return CheckResult(
            check=CHECK,
            outcome=Outcome.NEEDS_REVIEW,
            code="TX_CAPACITY_BORDERLINE",
            message=(
                f"Backhaul capacity {capacity} Mbps is within {band}% of the "
                f"{needed:.1f} Mbps requirement; transmission should confirm."
            ),
            evidence=evidence,
        )

    if capacity < needed:
        return CheckResult(
            check=CHECK,
            outcome=Outcome.FAIL,
            code="TX_INSUFFICIENT_CAPACITY",
            message=(
                f"Backhaul provides {capacity} Mbps but {needed:.1f} Mbps is needed "
                f"({required} Mbps + {spare_pct}% spare); short by {shortfall:.1f} Mbps."
            ),
            evidence=evidence,
            prerequisite=(
                f"Backhaul upgrade to at least {needed:.1f} Mbps "
                f"(+{shortfall:.1f} Mbps) before the capacity upgrade goes live."
            ),
        )

    return CheckResult(
        check=CHECK,
        outcome=Outcome.PASS,
        code="TX_OK",
        message=f"Backhaul has {capacity} Mbps against {needed:.1f} Mbps needed.",
        evidence=evidence,
    )
