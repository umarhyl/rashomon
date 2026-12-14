"""Red stub — test_policy_render: render(alert) == policies/alert_policy.txt.

C0 contract. M3 implements lib/policy_render.py; this test is the drift guard.
"""
import pytest


def test_render_matches_policy_verbatim():
    from lib.policy_render import render  # noqa: WPS433
    with open("policies/alert_policy.txt", encoding="utf-8") as fh:
        lines = [
            ln.strip() for ln in fh
            if ln.strip() and not ln.startswith("#")
        ]
    for line in lines:
        policy_ref, alert_type, body = line.split("|", 2)
        assert render(policy_ref, alert_type) == body
