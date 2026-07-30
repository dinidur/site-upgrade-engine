"""Civil works check.

Only runs for site types whose profile lists it (greenfield / indoor in the
default ruleset) -- that is the "only for certain site types" rule from the
brief, expressed as configuration rather than an `if site_type == ...`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..models import CheckResult, Outcome, SiteInput
from ..registry import register_check
from ._common import numeric_fields, param

CHECK = "civil_works"


@register_check(CHECK)
def civil_works_check(site: SiteInput, params: Mapping[str, Any]) -> CheckResult:
    required_space = float(param(params, "cabinet_footprint_sqm", 1.5))

    needs_cabinet = site.get("new_cabinet_required")
    if needs_cabinet is None:
        return CheckResult(
            check=CHECK,
            outcome=Outcome.NEEDS_REVIEW,
            code="CIVIL_MISSING_DATA",
            message="Cannot evaluate civil works: 'new_cabinet_required' is unknown.",
            evidence={"missing_fields": ["new_cabinet_required"]},
        )

    if needs_cabinet is not True:
        return CheckResult(
            check=CHECK,
            outcome=Outcome.PASS,
            code="CIVIL_NOT_APPLICABLE",
            message="No new cabinet required; no civil works needed.",
            evidence={"new_cabinet_required": False},
        )

    values, error = numeric_fields(CHECK, site, "available_floor_space_sqm")
    if error:
        return error
    available = values["available_floor_space_sqm"]

    evidence = {
        "available_floor_space_sqm": available,
        "cabinet_footprint_sqm": required_space,
        "new_cabinet_required": True,
    }

    if available < required_space:
        return CheckResult(
            check=CHECK,
            outcome=Outcome.FAIL,
            code="CIVIL_INSUFFICIENT_SPACE",
            message=(
                f"Available floor space {available} sqm is below the "
                f"{required_space} sqm cabinet footprint."
            ),
            evidence=evidence,
            prerequisite=(
                f"Civil works to free at least "
                f"{round(required_space - available, 2)} sqm of floor space."
            ),
        )

    return CheckResult(
        check=CHECK,
        outcome=Outcome.PASS,
        code="CIVIL_OK",
        message=f"Floor space {available} sqm fits the {required_space} sqm cabinet.",
        evidence=evidence,
    )
