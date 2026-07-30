"""Tests for the CLI surface: input formats, exit codes, output shape."""

from __future__ import annotations

import json
from pathlib import Path

from site_upgrade.cli import main

CONFIG = Path(__file__).resolve().parents[1] / "config" / "operator_default.yaml"
SAMPLES = Path(__file__).resolve().parents[1] / "samples"

HEALTHY = {
    "site_id": "SITE-CLI",
    "site_type": "rooftop",
    "current_load_pct": 88,
    "spectrum_available": True,
    "backhaul_capacity_mbps": 900,
    "backhaul_required_mbps": 600,
    "power_headroom_kw": 5.0,
    "power_required_kw": 2.8,
}


def run(capsys, *args) -> tuple[int, object]:
    code = main([*args, "-r", str(CONFIG)])
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip() else None)


def test_single_object_from_file(tmp_path, capsys):
    p = tmp_path / "s.json"
    p.write_text(json.dumps(HEALTHY))
    code, data = run(capsys, str(p))
    assert code == 0
    assert data["decision"] == "APPROVED"


def test_json_array_input(tmp_path, capsys):
    p = tmp_path / "s.json"
    rejected = {**HEALTHY, "site_id": "B", "spectrum_available": False}
    p.write_text(json.dumps([HEALTHY, rejected]))
    code, data = run(capsys, str(p))
    assert code == 0
    assert [d["decision"] for d in data] == ["APPROVED", "REJECTED"]


def test_jsonl_input_and_summary(capsys):
    code, data = run(capsys, str(SAMPLES / "sites.jsonl"), "--summary")
    assert code == 0
    assert sum(data["summary"].values()) == len(data["results"])
    assert data["summary"]["APPROVED"] > 0


def test_stdin_input(monkeypatch, capsys):
    import io
    import sys

    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(HEALTHY)))
    code, data = run(capsys, "-")
    assert code == 0
    assert data["site_id"] == "SITE-CLI"


def test_strict_mode_exit_code(tmp_path, capsys):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({**HEALTHY, "spectrum_available": False}))
    assert run(capsys, str(p), "--strict")[0] == 3


def test_bad_record_does_not_abort_the_batch(tmp_path, capsys):
    p = tmp_path / "s.jsonl"
    p.write_text(json.dumps(HEALTHY) + "\n" + json.dumps({"site_type": "rooftop"}) + "\n")
    code, data = run(capsys, str(p))
    assert code == 1
    assert [d["decision"] for d in data] == ["APPROVED", "ERROR"]


def test_bad_ruleset_returns_config_exit_code(tmp_path, capsys):
    code = main([str(SAMPLES / "site.json"), "-r", str(tmp_path / "missing.yaml")])
    assert code == 2


def test_missing_input_file_returns_input_exit_code(tmp_path, capsys):
    code = main([str(tmp_path / "nope.json"), "-r", str(CONFIG)])
    assert code == 1
