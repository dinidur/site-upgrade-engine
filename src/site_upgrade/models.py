"""Core domain types for the site capacity upgrade decision engine.

Everything here is a plain, immutable value object. Keeping the domain model
free of I/O and framework code is what lets the same objects be reused by a
CLI today and an HTTP handler tomorrow.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Outcome(str, Enum):
    """Result of a single check."""

    PASS = "PASS"
    FAIL = "FAIL"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class Decision(str, Enum):
    """Final decision for the whole site."""

    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class FailAction(str, Enum):
    """What the orchestrator does when a check returns FAIL.

    Declared per check in configuration, so the *dependency* between checks
    (see the RNP-vs-transmission asymmetry in the brief) is data, not code.
    """

    STOP = "stop"                              # hard stop -> REJECTED
    FLAG_PREREQUISITE = "flag_prerequisite"    # continue, record a prerequisite
    ESCALATE = "escalate"                      # continue, downgrade to NEEDS_REVIEW


@dataclass(frozen=True)
class SiteInput:
    """A site record submitted for an upgrade assessment.

    Unknown fields are intentionally *kept* rather than rejected: the brief
    states more fields may appear later, and a new check should be able to
    read them without changing this class.
    """

    site_id: str
    site_type: str
    attributes: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> SiteInput:
        data = dict(payload)
        site_id = data.pop("site_id", None)
        site_type = data.pop("site_type", None)
        if not site_id:
            raise ValueError("site_id is required")
        if not site_type:
            raise ValueError(f"site_type is required (site_id={site_id})")
        return cls(site_id=str(site_id), site_type=str(site_type).lower(), attributes=data)

    def get(self, key: str, default: Any = None) -> Any:
        return self.attributes.get(key, default)

    def has(self, *keys: str) -> bool:
        return all(self.attributes.get(k) is not None for k in keys)

    def missing(self, *keys: str) -> list[str]:
        return [k for k in keys if self.attributes.get(k) is None]


@dataclass(frozen=True)
class CheckResult:
    """Outcome of one check, plus enough evidence to explain it to a human."""

    check: str
    outcome: Outcome
    code: str                     # stable, machine-readable reason code
    message: str                  # human-readable explanation
    evidence: Mapping[str, Any] = field(default_factory=dict)
    prerequisite: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "check": self.check,
            "outcome": self.outcome.value,
            "code": self.code,
            "message": self.message,
            "evidence": dict(self.evidence),
        }
        if self.prerequisite:
            out["prerequisite"] = self.prerequisite
        return out


@dataclass(frozen=True)
class Assessment:
    """The full, auditable answer for one site."""

    site_id: str
    site_type: str
    decision: Decision
    reasons: list[str]
    results: list[CheckResult]
    prerequisites: list[str] = field(default_factory=list)
    skipped_checks: list[str] = field(default_factory=list)
    ruleset: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "site_id": self.site_id,
            "site_type": self.site_type,
            "decision": self.decision.value,
            "reasons": list(self.reasons),
            "prerequisites": list(self.prerequisites),
            "checks": [r.to_dict() for r in self.results],
            "skipped_checks": list(self.skipped_checks),
            "ruleset": self.ruleset,
        }
