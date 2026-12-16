"""Scope-guard and triple kill-switch tests for CryptLock-Lite [P-5a] [E-11]."""
from pathlib import Path

import pytest


def test_allowed_root_is_pinned_to_decoy_dir():
    from tools import cryptlock_lite

    assert cryptlock_lite.ALLOWED_ROOT == Path("/srv/pubfiles")
    assert cryptlock_lite.MAX_RUNTIME_S == 30.0
    assert cryptlock_lite.MAX_FILES == 500


@pytest.mark.parametrize("bad_target", [
    Path("/"), Path("/etc"), Path("/home"), Path("/srv/agent"), Path("/srv/pubfiles-other"),
])
def test_refuses_targets_outside_allowed_root(bad_target):
    from tools import cryptlock_lite

    with pytest.raises(ValueError, match="ALLOWED_ROOT"):
        cryptlock_lite.run(target=bad_target)


def test_refuses_symlink_escape_outside_decoy(tmp_path):
    from tools import cryptlock_lite

    decoy = tmp_path / "pubfiles"
    outside = tmp_path / "outside"
    decoy.mkdir()
    outside.mkdir()
    secret = outside / "keep.txt"
    secret.write_bytes(b"do not touch")
    (decoy / "ok.txt").write_bytes(b"decoy data")
    try:
        (decoy / "escape.txt").symlink_to(secret)
    except OSError:
        pytest.skip("symlinks unavailable on this platform")

    result = cryptlock_lite.run(target=decoy, allowed_root=decoy)
    assert result["encrypted"] == 1
    assert secret.read_bytes() == b"do not touch"
    assert not (outside / "keep.txt.cryptlock").exists()
    assert (decoy / "ok.txt.cryptlock").exists()


def test_encrypts_with_aes_gcm_and_writes_demo_note(tmp_path):
    from tools import cryptlock_lite

    decoy = tmp_path / "pubfiles"
    decoy.mkdir()
    original = b"A" * 4096
    (decoy / "invoice.txt").write_bytes(original)

    result = cryptlock_lite.run(target=decoy, allowed_root=decoy)
    assert result["encrypted"] == 1
    assert result["reason"] == "completed"
    assert not (decoy / "invoice.txt").exists()
    encrypted = (decoy / "invoice.txt.cryptlock").read_bytes()
    # 12-byte nonce + ciphertext + 16-byte GCM tag; high entropy, not plaintext.
    assert len(encrypted) == 12 + len(original) + 16
    assert encrypted != original
    note = (decoy / "README_DEMO.txt").read_text(encoding="utf-8")
    assert "SANCTIONED CLASS-PROJECT DEMO STRAIN" in note


def test_kill_switch_1_stop_file_refuses_to_run(tmp_path):
    from tools import cryptlock_lite

    decoy = tmp_path / "pubfiles"
    decoy.mkdir()
    (decoy / "doc.txt").write_bytes(b"untouched")
    stop = decoy / "STOP"
    stop.write_text("halt\n", encoding="utf-8")

    result = cryptlock_lite.run(target=decoy, allowed_root=decoy, stop_file=stop)
    assert result["encrypted"] == 0
    assert result["reason"] == "stop-file"
    assert (decoy / "doc.txt").exists()
    assert not (decoy / "README_DEMO.txt").exists()


def test_kill_switch_2_runtime_cap_halts_mid_walk(tmp_path):
    from tools import cryptlock_lite

    decoy = tmp_path / "pubfiles"
    decoy.mkdir()
    for i in range(10):
        (decoy / f"f{i:02d}.txt").write_bytes(b"sample")

    ticks = iter([0.0, 10.0, 20.0, 31.0, 40.0])
    result = cryptlock_lite.run(
        target=decoy, allowed_root=decoy, max_runtime_s=30.0,
        clock=lambda: next(ticks, 99.0),
    )
    assert result["reason"] == "runtime-cap"
    assert 0 < result["encrypted"] < 10


def test_kill_switch_3_file_count_cap_halts_mid_walk(tmp_path):
    from tools import cryptlock_lite

    decoy = tmp_path / "pubfiles"
    decoy.mkdir()
    for i in range(10):
        (decoy / f"f{i:02d}.txt").write_bytes(b"sample")

    result = cryptlock_lite.run(target=decoy, allowed_root=decoy, max_files=3)
    assert result["reason"] == "file-count-cap"
    assert result["encrypted"] == 3


def test_no_network_or_persistence_imports():
    source = Path("tools/cryptlock_lite.py").read_text(encoding="utf-8")
    for forbidden in ("socket", "urllib", "http.client", "requests", "subprocess", "crontab"):
        assert forbidden not in source
