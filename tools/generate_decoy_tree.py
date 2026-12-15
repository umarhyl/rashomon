#!/usr/bin/env python3
"""Generate a deterministic synthetic decoy tree for /srv/pubfiles (M2, P-5a test data).

Creates synthetic files only (no secrets). Default >300 files so S1 threshold
(>200 files/10 min) can be exercised on real data. Content is deterministic
given the same --seed.

Usage:
  python3 tools/generate_decoy_tree.py --root /srv/pubfiles --count 320 --seed 1
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path


def generate(root: str, count: int = 320, seed: int = 1, subdirs: int = 8) -> int:
    r = Path(root)
    r.mkdir(parents=True, exist_ok=True)
    for i in range(subdirs):
        (r / f"dept-{i:02d}").mkdir(parents=True, exist_ok=True)
    for i in range(count):
        sub = f"dept-{i % subdirs:02d}"
        name = f"report-{i:04d}.txt"
        p = r / sub / name
        h = hashlib.sha256(f"{seed}:{i}".encode()).hexdigest()
        content = (
            f"RRB DECOY FILE (synthetic, non-sensitive)\n"
            f"index={i}\nseed={seed}\nsha256={h}\n"
            "This file exists to support ransomware-detection drills.\n"
        )
        p.write_text(content, encoding="utf-8")
    return count


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--count", type=int, default=320)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--subdirs", type=int, default=8)
    args = ap.parse_args()
    if args.count < 1:
        raise SystemExit("count must be >= 1")
    n = generate(args.root, count=args.count, seed=args.seed, subdirs=args.subdirs)
    print(f"generated {n} files under {args.root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
