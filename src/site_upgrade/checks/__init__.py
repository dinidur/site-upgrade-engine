"""Importing this package registers every built-in check.

Third-party or operator-specific checks can be registered the same way from
any module that is imported before the engine runs.
"""

from . import civil_works, power, rnp, transmission  # noqa: F401

__all__ = ["rnp", "transmission", "power", "civil_works"]
