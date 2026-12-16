#!/usr/bin/env python3
"""Policy-vs-alert drift guard (P-5b).

Usage:
    python3 tools/policy_sync.py --dump
    python3 tools/policy_sync.py --check
    python3 tools/policy_sync.py --check --alerts /var/lib/rrb/alerts/alerts.jsonl

Single source of alert text: policies/alert_policy.txt (verbatim from policies/policy.md).
Exit code is 0 when drift == 0, non-zero otherwise.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Iterable

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def load_alert_policy(path: Path) -> list[tuple[str, str, str]]:
    entries: list[tuple[str, str, str]] = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("|", 2)
        if len(parts) != 3 or not all(p.strip() for p in parts):
            raise ValueError(f"{path}:{lineno}: expected POLICY_REF|ALERT_TYPE|BODY")
        entries.append((parts[0].strip(), parts[1].strip(), parts[2].strip()))
    return entries


def _iter_alert_records(alerts_path: Path) -> Iterable[tuple[str, dict]]:
    if alerts_path.is_dir():
        for child in sorted(alerts_path.iterdir()):
            if child.suffix in {".json", ".jsonl"}:
                yield from _iter_alert_records(child)
        return

    if alerts_path.suffix == ".jsonl":
        for lineno, raw in enumerate(alerts_path.read_text(encoding="utf-8").splitlines(), start=1):
            line = raw.strip()
            if not line:
                continue
            yield f"{alerts_path}:{lineno}", json.loads(line)
    else:
        yield str(alerts_path), json.loads(alerts_path.read_text(encoding="utf-8"))


def dump_policy(alert_policy_path: Path) -> int:
    entries = load_alert_policy(alert_policy_path)
    for policy_ref, alert_type, body in entries:
        print(f"{policy_ref}|{alert_type}|{body}")
    return 0


def check_policy(
    policy_md_path: Path,
    alert_policy_path: Path,
    alerts_path: Path | None = None,
) -> int:
    drifts: list[str] = []

    policy_md = policy_md_path.read_text(encoding="utf-8")
    clauses = dict(re.findall(r"\*\*(P-5[ac]) \([^\n]*?\)\.\*\*\s*(.*?)(?=\n\s*\n|\Z)", policy_md, re.S))
    try:
        entries = load_alert_policy(alert_policy_path)
    except ValueError as exc:
        print(f"DRIFT: {exc}")
        return 1

    if not entries:
        print(f"DRIFT: {alert_policy_path} contains no policy entries")
        return 1

    policy_map: dict[tuple[str, str], str] = {}
    expected = set(json.loads((REPO_ROOT / 'schemas/alert_record.json').read_text(encoding='utf-8'))['properties']['type']['enum'])
    if {kind for _, kind, _ in entries} != expected:
        drifts.append('alert types differ from alert/1 schema')
    for policy_ref, alert_type, body in entries:
        key = (policy_ref, alert_type)
        if key in policy_map:
            drifts.append(f'duplicate alert policy entry {policy_ref}|{alert_type}')
        policy_map[key] = body
        if _normalize_ws(body) != _normalize_ws(clauses.get(policy_ref, '')):
            drifts.append(
                f"alert_policy entry {policy_ref}|{alert_type} is not verbatim in {policy_md_path}"
            )

    # Check lib/policy_render.py when implemented (skip gracefully if D0 stub raises NotImplementedError).
    try:
        from lib.policy_render import render  # noqa: WPS433

        for policy_ref, alert_type, body in entries:
            try:
                rendered = render(policy_ref, alert_type)
            except NotImplementedError:
                break
            if rendered != body:
                drifts.append(
                    f"lib.policy_render.render({policy_ref!r}, {alert_type!r}) != {alert_policy_path}"
                )
    except ImportError:
        pass

    # Optionally validate emitted alert/1 records (fixtures or live dashboard feed).
    checked_alerts = 0
    if alerts_path is not None:
        if not alerts_path.exists():
            drifts.append(f"alerts path not found: {alerts_path}")
        else:
            for source, record in _iter_alert_records(alerts_path):
                checked_alerts += 1
                key = (record.get("policy_ref", ""), record.get("type", ""))
                if key not in policy_map:
                    drifts.append(f"{source}: unknown policy/type {key[0]}|{key[1]}")
                    continue
                if record.get("policy_text") != policy_map[key]:
                    drifts.append(
                        f"{source}: policy_text drift for {key[0]}|{key[1]}"
                    )

    if drifts:
        for item in drifts:
            print(f"DRIFT: {item}")
        print(f"policy_sync: FAILED ({len(drifts)} drift)")
        return 1

    extra = f", {checked_alerts} alert record(s) verified" if alerts_path is not None else ""
    print(f"policy_sync: OK (0 drift, {len(entries)} policy clauses{extra})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Dump or verify verbatim sync between policies/policy.md, policies/alert_policy.txt, and alerts."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--dump",
        action="store_true",
        help="Print all policy_ref|alert_type|verbatim_body entries.",
    )
    mode.add_argument(
        "--check",
        action="store_true",
        help="Check for 0 drift between policy.md, alert_policy.txt, policy_render.py, and optional alerts.",
    )
    parser.add_argument(
        "--policy-md",
        type=Path,
        default=Path("policies/policy.md"),
        help="Path to frozen policy.md (default: policies/policy.md).",
    )
    parser.add_argument(
        "--alert-policy",
        type=Path,
        default=Path("policies/alert_policy.txt"),
        help="Path to alert_policy.txt (default: policies/alert_policy.txt).",
    )
    parser.add_argument(
        "--alerts",
        type=Path,
        default=None,
        help="Optional path to alert/1 JSON/JSONL file or directory to verify against policy.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.dump:
        return dump_policy(args.alert_policy)
    return check_policy(args.policy_md, args.alert_policy, args.alerts)


if __name__ == "__main__":
    raise SystemExit(main())
