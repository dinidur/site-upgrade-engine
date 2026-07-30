"""Shared helpers for individual checks.

The two behaviours every check needs are: (1) refuse to guess when data is
missing, and (2) refuse to be confident when a value sits on a threshold.
Both map to NEEDS_REVIEW, which is exactly the "a human must look at it" case
in the brief.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..models import CheckResult, Outcome, SiteInput


def missing_data(check: str, site: SiteInput, *fields: str) -> CheckResult | None:
    """NEEDS_REVIEW if any required field is absent or null."""
    absent = site.missing(*fields)
    if not absent:
        return None
    return CheckResult(
        check=check,
        outcome=Outcome.NEEDS_REVIEW,
        code=f"{check.upper()}_MISSING_DATA",
        message=f"Cannot evaluate {check}: missing field(s) {', '.join(absent)}.",
        evidence={"missing_fields": absent},
    )


def as_number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def numeric_fields(check: str, site: SiteInput, *fields: str):
    """Return (values, error_result). error_result is None on success."""
    gate = missing_data(check, site, *fields)
    if gate is not None:
        return None, gate
    values = {}
    bad = []
    for f in fields:
        n = as_number(site.get(f))
        if n is None:
            bad.append(f)
        else:
            values[f] = n
    if bad:
        return None, CheckResult(
            check=check,
            outcome=Outcome.NEEDS_REVIEW,
            code=f"{check.upper()}_NON_NUMERIC",
            message=f"Cannot evaluate {check}: non-numeric value(s) for {', '.join(bad)}.",
            evidence={"non_numeric_fields": bad},
        )
    return values, None


def is_borderline(value: float, threshold: float, band_pct: float) -> bool:
    """True when `value` sits within +/- band_pct of `threshold`.

    Band is relative to the threshold so the same percentage means the same
    thing whether the units are Mbps or kW. A band of 0 disables the behaviour.
    """
    if band_pct <= 0:
        return False
    if threshold == 0:
        return abs(value) <= band_pct / 100.0
    return abs(value - threshold) <= abs(threshold) * (band_pct / 100.0)


def param(params: Mapping[str, Any], key: str, default: Any) -> Any:
    value = params.get(key, default)
    return default if value is None else value
