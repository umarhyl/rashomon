"""M4 restore contract tests (P-6).

Covers the restore/1 event stream fixture, the shell event emitter, and the
timed restore pipeline script invariants.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
SCHEMA = json.loads((ROOT / "schemas" / "restore_events.json").read_text(encoding="utf-8"))
EMITTER = ROOT / "restore" / "events_emitter.sh"
RESTORE = ROOT / "restore" / "restore.sh"
STEPS = [
    "verify-generations",
    "select",
    "azcopy-download",
    "restic-restore",
    "verify",
    "report",
]


def _bash() -> str:
    shell = shutil.which("bash") or shutil.which("sh")
    if not shell:
        pytest.skip("bash/sh not available")
    return shell


def _posix(path: Path) -> str:
    if os.name == "nt":
        resolved = path.resolve().as_posix()
        return f"/mnt/{resolved[0].lower()}{resolved[2:]}"
    return str(path)


def _env(events_file: str) -> dict[str, str]:
    env = {**os.environ, "RRB_EVENTS_FILE": events_file}
    if os.name == "nt":
        existing = env.get("WSLENV", "")
        env["WSLENV"] = f"{existing}:RRB_EVENTS_FILE" if existing else "RRB_EVENTS_FILE"
    return env


def test_restore_fixture_is_schema_valid_and_first_progress_has_total():
    events = [
        json.loads(line)
        for line in (FIX / "restore" / "restore-latest.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert events
    for event in events:
        jsonschema.validate(event, SCHEMA)
    first_progress = next(
        e for e in events if e["step"] == "verify" and e["status"] == "progress"
    )
    assert "files_total" in first_progress


def test_events_emitter_writes_schema_valid_jsonl(tmp_path):
    bash = _bash()
    assert EMITTER.is_file()
    env = _env("restore-latest.jsonl")

    def emit(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [bash, _posix(EMITTER), *args], cwd=tmp_path, env=env,
            capture_output=True, text=True,
        )

    for args in [
        ("verify", "start", "--detail", "Comparing checksums"),
        ("verify", "progress", "--done", "1", "--total", "2", "--detail", "50% verified"),
        ("report", "ok", "--detail", 'quote " and \\ slash'),
    ]:
        result = emit(*args)
        assert result.returncode == 0, result.stderr

    lines = (tmp_path / "restore-latest.jsonl").read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in lines]
    for event in events:
        jsonschema.validate(event, SCHEMA)
    assert events[0]["step"] == "verify" and events[0]["status"] == "start"
    assert events[1]["files_done"] == 1 and events[1]["files_total"] == 2
    assert events[2]["detail"] == 'quote " and \\ slash'


def test_events_emitter_rejects_invalid_inputs(tmp_path):
    bash = _bash()
    env = _env("events.jsonl")
    for args in [
        ["bogus-step", "ok"],
        ["verify", "bogus-status"],
        ["verify", "progress", "--done", "1"],
    ]:
        result = subprocess.run(
            [bash, _posix(EMITTER), *args], cwd=tmp_path, env=env,
            capture_output=True, text=True,
        )
        assert result.returncode != 0
    assert not (tmp_path / "events.jsonl").exists()


def test_restore_script_invariants():
    bash = _bash()
    assert RESTORE.is_file()
    syntax = subprocess.run(
        [bash, "-n", _posix(RESTORE)], capture_output=True, text=True
    )
    assert syntax.returncode == 0, syntax.stderr
    text = RESTORE.read_text(encoding="utf-8")
    assert "873" not in text
    assert "RRB_READ_SAS" in text and "sp=rl" in text
    assert "RRB_BLOB_VERSION_ID" in text and "versionid" in text.lower()
    assert "sha256" in text.lower()
    assert "events_emitter.sh" in text
    positions = [text.index(f'"${{EMITTER[@]}}" {step} ') for step in STEPS]
    assert positions == sorted(positions)


def test_restore_script_refuses_missing_credentials():
    bash = _bash()
    assert RESTORE.is_file()
    env = {k: v for k, v in os.environ.items() if not k.startswith("RRB_")}
    result = subprocess.run(
        [bash, "restore/restore.sh"], cwd=ROOT, env=env,
        capture_output=True, text=True, timeout=20,
    )
    assert result.returncode != 0
