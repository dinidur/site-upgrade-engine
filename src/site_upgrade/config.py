"""Ruleset loading and validation.

A *ruleset* is a YAML file that owns every operator-specific decision:
thresholds, which checks run for which site type, the order they run in, and
what a failure means. The Python code owns only the mechanics of evaluating
them. Swapping operators is therefore a `--ruleset` flag, not a code change.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError
from .models import FailAction
from .registry import get_check

DEFAULT_RULESET = Path(__file__).resolve().parents[2] / "config" / "operator_default.yaml"
ENV_VAR = "SITE_UPGRADE_RULESET"


@dataclass(frozen=True)
class CheckConfig:
    name: str
    params: Mapping[str, Any] = field(default_factory=dict)
    on_fail: FailAction = FailAction.STOP
    enabled: bool = True


@dataclass(frozen=True)
class RuleSet:
    name: str
    version: str
    checks: Mapping[str, CheckConfig]
    profiles: Mapping[str, list[str]]
    default_profile: str = "default"
    unknown_site_type: str = "review"   # "review" | "default_profile" | "error"

    def checks_for(self, site_type: str) -> list[CheckConfig] | None:
        """Ordered checks for a site type, or None if the type is unknown."""
        names = self.profiles.get(site_type)
        if names is None:
            if self.unknown_site_type == "default_profile":
                names = self.profiles.get(self.default_profile)
            else:
                return None
        if names is None:
            return None
        return [self.checks[n] for n in names if self.checks[n].enabled]

    def disabled_for(self, site_type: str) -> list[str]:
        names = self.profiles.get(site_type) or []
        return [n for n in names if not self.checks[n].enabled]


def _require(mapping: Mapping[str, Any], key: str, ctx: str) -> Any:
    if key not in mapping:
        raise ConfigError(f"missing '{key}' in {ctx}")
    return mapping[key]


def load_ruleset(path: str | os.PathLike[str] | None = None) -> RuleSet:
    """Load and validate a ruleset.

    Resolution order: explicit argument -> SITE_UPGRADE_RULESET env var ->
    the bundled default. The env var exists so a deployed service can be
    pointed at a mounted config without changing its command line.
    """
    resolved = Path(path or os.environ.get(ENV_VAR) or DEFAULT_RULESET)
    if not resolved.is_file():
        raise ConfigError(f"ruleset file not found: {resolved}")

    try:
        raw = yaml.safe_load(resolved.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {resolved}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"ruleset root must be a mapping: {resolved}")

    checks: dict[str, CheckConfig] = {}
    raw_checks = _require(raw, "checks", str(resolved))
    if not isinstance(raw_checks, dict) or not raw_checks:
        raise ConfigError("'checks' must be a non-empty mapping")

    for name, body in raw_checks.items():
        body = body or {}
        if not isinstance(body, dict):
            raise ConfigError(f"check '{name}' must be a mapping")
        get_check(name)  # fail fast if the config names a check nobody implements
        raw_action = str(body.get("on_fail", FailAction.STOP.value))
        try:
            action = FailAction(raw_action)
        except ValueError:
            raise ConfigError(
                f"check '{name}': unknown on_fail '{raw_action}'. "
                f"Allowed: {[a.value for a in FailAction]}"
            ) from None
        params = body.get("params") or {}
        if not isinstance(params, dict):
            raise ConfigError(f"check '{name}': 'params' must be a mapping")
        checks[name] = CheckConfig(
            name=name,
            params=params,
            on_fail=action,
            enabled=bool(body.get("enabled", True)),
        )

    raw_profiles = _require(raw, "site_type_profiles", str(resolved))
    if not isinstance(raw_profiles, dict) or not raw_profiles:
        raise ConfigError("'site_type_profiles' must be a non-empty mapping")

    profiles: dict[str, list[str]] = {}
    for site_type, body in raw_profiles.items():
        body = body or {}
        names = body.get("checks") if isinstance(body, dict) else body
        if not isinstance(names, list) or not names:
            raise ConfigError(f"profile '{site_type}' must list at least one check")
        for n in names:
            if n not in checks:
                raise ConfigError(
                    f"profile '{site_type}' references undefined check '{n}'"
                )
        if len(set(names)) != len(names):
            raise ConfigError(f"profile '{site_type}' lists a check twice")
        profiles[str(site_type).lower()] = list(names)

    default_profile = str(raw.get("default_profile", "default")).lower()
    if default_profile not in profiles:
        raise ConfigError(f"default_profile '{default_profile}' is not defined")

    unknown = str(raw.get("unknown_site_type", "review"))
    if unknown not in {"review", "default_profile", "error"}:
        raise ConfigError(
            "unknown_site_type must be one of: review, default_profile, error"
        )

    return RuleSet(
        name=str(raw.get("operator", resolved.stem)),
        version=str(raw.get("version", "0")),
        checks=checks,
        profiles=profiles,
        default_profile=default_profile,
        unknown_site_type=unknown,
    )
