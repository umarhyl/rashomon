#!/usr/bin/env python3
"""Generate/verify a deterministic sha256 baseline manifest (M2, Act 0).

Manifest format (text, stable):
  <sha256>  <relative/path>

Paths are relative to --root and sorted lexicographically. This file is used
for restore verification (P-6) and must be anchored off-machine by the team.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def iter_files(root: Path):
    for p in sorted(root.rglob("*")):
        if p.is_file():
            yield p


def generate(root: Path, out: Path) -> int:
    lines = []
    for p in iter_files(root):
        rel = p.relative_to(root).as_posix()
        lines.append(f"{sha256_file(p)}  {rel}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return 0


def _normalize_rel(rel: str) -> str:
    # plain `sha256sum` emits "./"-prefixed paths; this tool does not
    while rel.startswith("./"):
        rel = rel[2:]
    return rel


def verify(root: Path, manifest: Path) -> int:
    expected = []
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, rel = line.split("  ", 1)
        expected.append((digest, _normalize_rel(rel)))
    # check all expected exist and match
    ok = True
    for digest, rel in expected:
        p = root / rel
        if not p.is_file():
            print(f"MISSING: {rel}")
            ok = False
            continue
        got = sha256_file(p)
        if got != digest:
            print(f"MISMATCH: {rel}")
            ok = False
    # also detect extra files
    expected_set = {rel for _, rel in expected}
    for p in iter_files(root):
        rel = p.relative_to(root).as_posix()
        if rel not in expected_set:
            print(f"EXTRA: {rel}")
            ok = False
    if ok:
        print("OK: manifest matches")
        return 0
    return 1


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--root", required=True)
    g.add_argument("--out", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--root", required=True)
    v.add_argument("--manifest", required=True)
    args = ap.parse_args()
    if args.cmd == "generate":
        return generate(Path(args.root), Path(args.out))
    return verify(Path(args.root), Path(args.manifest))


if __name__ == "__main__":
    raise SystemExit(main())
