"""Check registry.

Checks register themselves by name; configuration then refers to them by that
name. Adding a new check means adding a module and one config block -- the
engine is never edited. This is the seam that makes the rules configurable and
the codebase reusable across operators.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .errors import ConfigError
from .models import CheckResult, SiteInput

CheckFn = Callable[[SiteInput, Mapping[str, Any]], CheckResult]

_REGISTRY: dict[str, CheckFn] = {}


def register_check(name: str) -> Callable[[CheckFn], CheckFn]:
    def decorator(fn: CheckFn) -> CheckFn:
        if name in _REGISTRY:
            raise ConfigError(f"check '{name}' is already registered")
        _REGISTRY[name] = fn
        return fn

    return decorator


def get_check(name: str) -> CheckFn:
    try:
        return _REGISTRY[name]
    except KeyError:
        raise ConfigError(
            f"unknown check '{name}'. Registered checks: {sorted(_REGISTRY)}"
        ) from None


def registered_checks() -> list[str]:
    return sorted(_REGISTRY)
