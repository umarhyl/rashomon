"""Check the unit-file precedence required by the backup abort contract."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("systemctl") is None, reason="systemctl is unavailable")
def test_runtime_mask_requires_backup_unit_below_run_directory(tmp_path):
    unit = "rrb-mask-layout-test.service"
    local = tmp_path / "etc/systemd/system" / unit
    vendor = tmp_path / "usr/lib/systemd/system" / unit
    local.parent.mkdir(parents=True)
    vendor.parent.mkdir(parents=True)
    local.write_text("[Service]\nExecStart=/bin/true\n")
    base = ["systemctl", f"--root={tmp_path}"]
    subprocess.run(base + ["--runtime", "mask", unit], check=True, capture_output=True)
    before = subprocess.run(base + ["is-enabled", unit], capture_output=True, text=True)
    assert before.stdout.strip() != "masked-runtime"
    local.rename(vendor)
    after = subprocess.run(base + ["is-enabled", unit], capture_output=True, text=True)
    assert after.stdout.strip() == "masked-runtime"
