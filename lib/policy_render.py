# lib/policy_render.py — single render function for alert text.
# D0 contract: render(alert) == policies/alert_policy.txt line, string-equal.
# Used by: evaluator (emission), dashboard (render), tools/policy_sync.py (drift check).
# NEVER re-parse or hand-write alert text anywhere else.
from pathlib import Path

POLICY = Path(__file__).resolve().parents[1] / "policies" / "alert_policy.txt"


def render(policy_ref: str, alert_type: str) -> str:
    for line in POLICY.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        ref, kind, body = line.split("|", 2)
        if (ref, kind) == (policy_ref, alert_type):
            return body
    raise KeyError((policy_ref, alert_type))
