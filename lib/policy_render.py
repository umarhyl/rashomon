# lib/policy_render.py — single render function for alert text.
# D0 contract: render(alert) == policies/alert_policy.txt line, string-equal.
# Used by: evaluator (emission), dashboard (render), tools/policy_sync.py (drift check).
# NEVER re-parse or hand-write alert text anywhere else.
# TODO (M3, C0): implement.
def render(policy_ref: str, alert_type: str) -> str:
    raise NotImplementedError("C0 contract — M3 implements on D0")
