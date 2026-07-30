"""Command-line entrypoint.

Deliberately thin: it parses arguments, reads input, calls the engine and
writes JSON. An HTTP handler would replace only the first and last steps.
Exit codes are meaningful so this can run inside a batch job:

    0  every site assessed (whatever the decisions were)
    1  at least one site could not be assessed
    2  configuration or usage error
    3  at least one site was REJECTED   (only with --strict)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from .config import load_ruleset
from .engine import DecisionEngine
from .errors import ConfigError, InvalidSiteError, SiteUpgradeError
from .models import Decision

EXIT_OK, EXIT_INPUT_ERROR, EXIT_CONFIG_ERROR, EXIT_REJECTED = 0, 1, 2, 3


def _configure_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stderr,
    )


def _read_payloads(source: str | None) -> Iterator[dict[str, Any]]:
    """Accept a JSON object, a JSON array, or JSON Lines, from a file or stdin."""
    text = sys.stdin.read() if source in (None, "-") else Path(source).read_text("utf-8")
    text = text.strip()
    if not text:
        return

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        for lineno, line in enumerate(text.splitlines(), start=1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                raise InvalidSiteError(f"line {lineno} is not valid JSON: {exc}") from exc
        return

    if isinstance(parsed, list):
        yield from parsed
    elif isinstance(parsed, dict):
        yield parsed
    else:
        raise InvalidSiteError("input must be a JSON object, array, or JSON Lines")


def _summarise(rows: Iterable[dict[str, Any]]) -> dict[str, int]:
    summary = {d.value: 0 for d in Decision}
    summary["ERROR"] = 0
    for row in rows:
        key = row.get("decision", "ERROR")
        summary[key] = summary.get(key, 0) + 1
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="site-upgrade",
        description="Assess mobile site capacity upgrade requests against a ruleset.",
    )
    parser.add_argument(
        "input",
        nargs="?",
        default="-",
        help="path to a JSON / JSON Lines file, or '-' for stdin (default)",
    )
    parser.add_argument(
        "-r", "--ruleset", help="path to a ruleset YAML file (default: bundled ruleset)"
    )
    parser.add_argument(
        "--summary", action="store_true", help="append a decision count summary"
    )
    parser.add_argument(
        "--compact", action="store_true", help="emit one JSON object per line"
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="exit 3 if any site is REJECTED (useful in pipelines)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _configure_logging(args.verbose)

    try:
        engine = DecisionEngine(load_ruleset(args.ruleset))
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR

    rows: list[dict[str, Any]] = []
    had_error = False

    try:
        payloads = list(_read_payloads(args.input))
    except (OSError, SiteUpgradeError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return EXIT_INPUT_ERROR

    for payload in payloads:
        try:
            rows.append(engine.assess(payload).to_dict())
        except SiteUpgradeError as exc:
            had_error = True
            rows.append(
                {
                    "site_id": (payload or {}).get("site_id"),
                    "decision": "ERROR",
                    "reasons": [str(exc)],
                }
            )

    output: Any = rows[0] if len(rows) == 1 and not args.summary else rows
    if args.summary:
        output = {"results": rows, "summary": _summarise(rows)}

    if args.compact and isinstance(output, list):
        for row in output:
            print(json.dumps(row, separators=(",", ":")))
    else:
        print(json.dumps(output, indent=2))

    if had_error:
        return EXIT_INPUT_ERROR
    if args.strict and any(r.get("decision") == Decision.REJECTED.value for r in rows):
        return EXIT_REJECTED
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
