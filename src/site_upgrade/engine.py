"""Decision engine.

The engine knows *how* to run checks and combine their outcomes. It knows
nothing about backhaul, spectrum or kilowatts -- that lives in the checks --
and nothing about thresholds or ordering -- that lives in the ruleset.

Aggregation rules:
  * checks run in the order the profile lists them (RNP first, as the brief
    describes an ordered manual process);
  * a FAIL applies the check's configured `on_fail` action;
  * `stop` short-circuits: remaining checks are recorded as skipped;
  * severity precedence for the final decision is REJECTED > NEEDS_REVIEW >
    APPROVED, so no failure can be masked by a later pass.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from . import checks as _checks  # noqa: F401  (import registers the built-ins)
from .config import RuleSet, load_ruleset
from .errors import InvalidSiteError
from .models import (
    Assessment,
    CheckResult,
    Decision,
    FailAction,
    Outcome,
    SiteInput,
)
from .registry import get_check

logger = logging.getLogger(__name__)

_SEVERITY = {Decision.APPROVED: 0, Decision.NEEDS_REVIEW: 1, Decision.REJECTED: 2}


class DecisionEngine:
    """Evaluates sites against a ruleset. Stateless and safe to reuse."""

    def __init__(self, ruleset: RuleSet | None = None) -> None:
        self.ruleset = ruleset or load_ruleset()

    # -- public API ---------------------------------------------------------

    def assess(self, payload: Mapping[str, Any] | SiteInput) -> Assessment:
        site = payload if isinstance(payload, SiteInput) else self._parse(payload)
        plan = self.ruleset.checks_for(site.site_type)

        if plan is None:
            return self._unknown_site_type(site)

        results: list[CheckResult] = []
        prerequisites: list[str] = []
        reasons: list[str] = []
        skipped: list[str] = []
        decision = Decision.APPROVED
        stopped = False

        for index, cfg in enumerate(plan):
            if stopped:
                skipped.extend(c.name for c in plan[index:])
                break

            result = self._run_one(cfg.name, site, cfg.params)
            results.append(result)

            if result.outcome is Outcome.PASS:
                continue

            if result.outcome is Outcome.NEEDS_REVIEW:
                decision = self._escalate(decision, Decision.NEEDS_REVIEW)
                reasons.append(f"[{cfg.name}] {result.message}")
                continue

            # FAIL -- the ruleset decides what a failure means here.
            reasons.append(f"[{cfg.name}] {result.message}")
            if cfg.on_fail is FailAction.STOP:
                decision = self._escalate(decision, Decision.REJECTED)
                stopped = True
            elif cfg.on_fail is FailAction.FLAG_PREREQUISITE:
                if result.prerequisite:
                    prerequisites.append(result.prerequisite)
                else:
                    prerequisites.append(f"Resolve {cfg.name} failure: {result.code}")
            elif cfg.on_fail is FailAction.ESCALATE:
                decision = self._escalate(decision, Decision.NEEDS_REVIEW)

        skipped.extend(self.ruleset.disabled_for(site.site_type))

        if decision is Decision.APPROVED and not reasons:
            reasons.append("All applicable checks passed.")
        if prerequisites and decision is Decision.APPROVED:
            reasons.append(
                "Approved subject to prerequisite work being completed first."
            )

        assessment = Assessment(
            site_id=site.site_id,
            site_type=site.site_type,
            decision=decision,
            reasons=reasons,
            results=results,
            prerequisites=prerequisites,
            skipped_checks=skipped,
            ruleset=f"{self.ruleset.name} v{self.ruleset.version}",
        )
        logger.info(
            "assessed site_id=%s site_type=%s decision=%s checks=%d prerequisites=%d",
            assessment.site_id,
            assessment.site_type,
            assessment.decision.value,
            len(results),
            len(prerequisites),
        )
        return assessment

    def assess_many(self, payloads) -> list[Assessment]:
        return [self.assess(p) for p in payloads]

    # -- internals ----------------------------------------------------------

    @staticmethod
    def _parse(payload: Mapping[str, Any]) -> SiteInput:
        try:
            return SiteInput.from_dict(payload)
        except ValueError as exc:
            raise InvalidSiteError(str(exc)) from exc

    @staticmethod
    def _escalate(current: Decision, candidate: Decision) -> Decision:
        return candidate if _SEVERITY[candidate] > _SEVERITY[current] else current

    @staticmethod
    def _run_one(name: str, site: SiteInput, params: Mapping[str, Any]) -> CheckResult:
        """Run a check, converting an unexpected crash into NEEDS_REVIEW.

        A buggy or newly added check must never silently approve or reject a
        site; the safe failure mode is to hand it to a human.
        """
        try:
            return get_check(name)(site, params)
        except Exception:  # noqa: BLE001 - deliberate containment boundary
            logger.exception("check '%s' raised for site '%s'", name, site.site_id)
            return CheckResult(
                check=name,
                outcome=Outcome.NEEDS_REVIEW,
                code=f"{name.upper()}_CHECK_ERROR",
                message=(
                    f"The {name} check failed to execute; routed to manual review."
                ),
                evidence={"error": "internal_check_error"},
            )

    def _unknown_site_type(self, site: SiteInput) -> Assessment:
        if self.ruleset.unknown_site_type == "error":
            raise InvalidSiteError(
                f"no profile configured for site_type '{site.site_type}'"
            )
        message = (
            f"No check profile is configured for site type '{site.site_type}'; "
            "routed to manual review."
        )
        return Assessment(
            site_id=site.site_id,
            site_type=site.site_type,
            decision=Decision.NEEDS_REVIEW,
            reasons=[message],
            results=[
                CheckResult(
                    check="profile",
                    outcome=Outcome.NEEDS_REVIEW,
                    code="UNKNOWN_SITE_TYPE",
                    message=message,
                    evidence={"known_site_types": sorted(self.ruleset.profiles)},
                )
            ],
            ruleset=f"{self.ruleset.name} v{self.ruleset.version}",
        )


def assess_site(
    payload: Mapping[str, Any], ruleset_path: str | None = None
) -> dict[str, Any]:
    """One-shot convenience wrapper -- the function an API handler would call."""
    return DecisionEngine(load_ruleset(ruleset_path)).assess(payload).to_dict()
