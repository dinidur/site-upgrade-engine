"""Exception hierarchy. One base class so callers can catch everything ours."""

from __future__ import annotations


class SiteUpgradeError(Exception):
    """Base class for all errors raised by this package."""


class ConfigError(SiteUpgradeError):
    """Ruleset file is missing, malformed, or references an unknown check."""


class InvalidSiteError(SiteUpgradeError):
    """The submitted site payload is not usable at all (e.g. no site_id)."""
