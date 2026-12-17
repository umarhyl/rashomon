"""Scope/safety tests for dbdump_shred_lite (M1, drill automation).

Mirrors tests/test_cryptlock_scope.py: the db attack simulator must obey the
same pinned-root + triple-kill-switch law as CryptLock-Lite, pinned to the
db-01 watched tree /srv/dbdumps.
"""
from __future__ import annotations

import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

TOOL = "dbdump_shred_lite"


def test_allowed_root_is_pinned_to_dbdumps():
    mod = __import__(TOOL)
    assert mod.ALLOWED_ROOT == Path("/srv/dbdumps")


@pytest.mark.parametrize(
    "bad_target",
    ["/srv/pubfiles", "/etc", "/srv/sftp/pubfiles", "/srv/agent", "/home"],
)
def test_refuses_targets_outside_allowed_root(bad_target):
    mod = __import__(TOOL)
    with pytest.raises(ValueError):
        mod.run(target=Path(bad_target), allowed_root=mod.ALLOWED_ROOT)


def test_refuses_symlink_escape_outside_dbdumps(tmp_path):
    mod = __import__(TOOL)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "innocent.sql").write_text("SELECT 1;", encoding="utf-8")
    root = tmp_path / "dbdumps"
    root.mkdir()
    link = root / "escape.sql"
    link.symlink_to(outside / "innocent.sql")
    result = mod.run(
        target=root,
        allowed_root=root,
        clock=lambda: 0.0,
    )
    assert result["encrypted"] == 0
    assert (outside / "innocent.sql").read_text(encoding="utf-8") == "SELECT 1;"


def test_encrypts_with_aes_gcm_and_writes_demo_note(tmp_path):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    mod = __import__(TOOL)
    root = tmp_path
    (root / "db-dump-001.sql").write_text("SELECT 1;", encoding="utf-8")
    (root / "db-dump-002.sql").write_text("SELECT 2;", encoding="utf-8")
    result = mod.run(target=root, allowed_root=root, clock=lambda: 0.0)
    assert result["encrypted"] == 2
    enc1 = root / "db-dump-001.sql" + mod.SUFFIX if hasattr(root, "__add__") else root / ("db-dump-001.sql" + mod.SUFFIX)
    blob = enc1.read_bytes()
    nonce, ciphertext = blob[:12], blob[12:]
    key_material = _recover_key(root)
    plaintext = AESGCM(key_material).decrypt(nonce, ciphertext, None)
    assert plaintext == b"SELECT 1;"
    assert (root / mod.NOTE_NAME).exists()
    assert mod.BANNER in (root / mod.NOTE_NAME).read_text(encoding="utf-8")
    assert not (root / "db-dump-001.sql").exists()


def _recover_key(root: Path) -> bytes:
    import base64
    import json

    notes = json.loads((root / "key-evidence.json").read_text(encoding="utf-8"))
    return base64.b64decode(notes["drill_key_b64"])


def test_kill_switch_1_stop_file_refuses_to_run(tmp_path):
    mod = __import__(TOOL)
    (tmp_path / "db-dump-001.sql").write_text("SELECT 1;", encoding="utf-8")
    (tmp_path / "STOP").write_text("", encoding="utf-8")
    result = mod.run(target=tmp_path, allowed_root=tmp_path, clock=lambda: 0.0)
    assert result["encrypted"] == 0
    assert result["reason"] == "stop-file"
    assert (tmp_path / "db-dump-001.sql").read_text(encoding="utf-8") == "SELECT 1;"


def test_kill_switch_2_runtime_cap_halts_mid_walk(tmp_path):
    mod = __import__(TOOL)
    for i in range(5):
        (tmp_path / f"db-dump-{i:03}.sql").write_text("SELECT 1;", encoding="utf-8")
    ticks = iter([0.0, 0.0, 100.0])

    def clock():
        return next(ticks)

    result = mod.run(target=tmp_path, allowed_root=tmp_path, clock=clock)
    assert result["encrypted"] == 1
    assert result["reason"] == "runtime-cap"


def test_kill_switch_3_file_count_cap_halts_mid_walk(tmp_path):
    mod = __import__(TOOL)
    for i in range(5):
        (tmp_path / f"db-dump-{i:03}.sql").write_text("SELECT 1;", encoding="utf-8")
    result = mod.run(
        target=tmp_path, allowed_root=tmp_path, clock=lambda: 0.0, max_files=2
    )
    assert result["encrypted"] == 2
    assert result["reason"] == "file-count-cap"


def test_no_network_or_persistence_imports():
    src = (ROOT / "tools" / f"{TOOL}.py").read_text(encoding="utf-8")
    for banned in ("socket", "urllib", "requests", "subprocess", "ctypes"):
        assert banned not in src, f"banned import/module: {banned}"
