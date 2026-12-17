"""Compare a restored snapshot with a trusted SHA-256 baseline."""
import os
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone

from tools.baseline_manifest import sha256_file
from .snapshots_cache import _atomic_write_json


def compare_baseline(root: Path, manifest: Path) -> dict:
    expected = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        digest, separator, name = line.partition("  ")
        while name.startswith("./"):
            name = name[2:]
        path = PurePosixPath(name)
        if (not separator or not re.fullmatch(r"[0-9a-f]{64}", digest) or not name
                or path.is_absolute() or ".." in path.parts or "\\" in name
                or str(path) != name or name in expected):
            raise ValueError("invalid baseline entry")
        expected[name] = digest
    if not expected or not root.is_dir():
        raise ValueError("baseline or restored tree is empty")
    actual = {}
    def fail(error):
        raise error

    for directory, dirs, files in os.walk(root, followlinks=False, onerror=fail):
        for name in dirs + files:
            path = Path(directory) / name
            if path.is_symlink():
                raise ValueError("symlink in restored tree")
        for name in files:
            path = Path(directory) / name
            if not path.is_file():
                raise ValueError("unexpected restored entry")
            actual[path.relative_to(root).as_posix()] = sha256_file(path)
    common = expected.keys() & actual.keys()
    return {"expected_files": len(expected),
            "matched_files": sum(expected[p] == actual[p] for p in common),
            "missing_files": len(expected.keys() - actual.keys()),
            "changed_files": sum(expected[p] != actual[p] for p in common),
            "extra_files": len(actual.keys() - expected.keys())}


def verify_snapshot(restic, repo, password, snapshot, mount, manifest):
    manifest = Path(manifest)
    result = {"baseline_sha256": None, "status": "verification-error",
              "expected_files": 0, "matched_files": 0, "missing_files": 0,
              "changed_files": 0, "extra_files": 0}
    path = PurePosixPath(mount)
    if not path.is_absolute() or ".." in path.parts or str(path) != mount:
        return result
    try:
        result["baseline_sha256"] = sha256_file(manifest)
        with tempfile.TemporaryDirectory(prefix="rrb-snapshot-verify-") as target:
            stats = subprocess.run([restic, "-r", repo, "--password-file", password,
                                    "stats", "--json", "--no-lock", snapshot],
                                   capture_output=True, timeout=60)
            if stats.returncode:
                return result
            size = json.loads(stats.stdout)["total_size"]
            if type(size) is not int or size < 0 or size * 2 + 1024**3 > shutil.disk_usage(target).free:
                return result
            cmd = [restic, "-r", repo, "--password-file", password, "restore", snapshot,
                   "--no-lock", "--verify", "--target", target]
            proc = subprocess.run(cmd, capture_output=True, timeout=300)
            if proc.returncode != 0:
                return result
            counts = compare_baseline(Path(target).joinpath(*path.parts[1:]), manifest)
            if sha256_file(manifest) != result["baseline_sha256"]:
                return result
            result.update(counts)
            result["status"] = ("verified" if not any(counts[k] for k in
                                ("missing_files", "changed_files", "extra_files")) else "mismatch")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        pass
    return result


def publish_check(restic, repo, password, vm, mount, manifest, cache, output):
    snapshots = json.loads(Path(cache).read_text(encoding="utf-8"))["snapshots"]
    latest = max(snapshots, key=lambda s: datetime.fromisoformat(s["time"].replace("Z", "+00:00")).timestamp())
    try:
        baseline_hash = sha256_file(Path(manifest))
    except OSError:
        baseline_hash = None
    try:
        previous = json.loads(Path(output).read_text(encoding="utf-8"))
        if (previous["snapshot_id"] == latest["id"] and previous["baseline_sha256"] == baseline_hash
                and previous["status"] in {"verified", "mismatch"}):
            return previous
    except (OSError, ValueError, KeyError, TypeError):
        pass
    record = {"schema": "backup-check/1", "vm": vm, "snapshot_id": latest["id"],
              "detected_at": datetime.now(timezone.utc).isoformat(),
              **verify_snapshot(restic, repo, password, latest["id"], mount, manifest)}
    _atomic_write_json(str(output), record)
    return record
