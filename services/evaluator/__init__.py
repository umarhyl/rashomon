"""One evaluator per watched tree. Only pass successful, complete listings."""
from collections import deque
from datetime import datetime, timezone

from lib.policy_render import render

WINDOW = 600
THRESHOLD = 200


def _utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat().replace("+00:00", "Z")


class Evaluator:
    def __init__(self, vm: str, watched_tree: str):
        self.vm = vm
        self.watched_tree = watched_tree
        self.previous = None
        self.batches = deque()
        self.cooldown_until = 0
        self.change_rate = None
        self.observed_since = None
        self.last_observation = None

    def observe(self, listing: dict, now: float) -> dict | None:
        """Compare path -> metadata snapshots at mgmt Unix time."""
        old = self.previous
        self.previous = listing.copy()
        self.change_rate = None
        last = self.last_observation
        self.last_observation = now
        if old is None:
            self.observed_since = now
            return None

        if self.observed_since is None or last is None or now - last > 60 or now < last:
            self.observed_since = now

        changed = old.keys() ^ listing.keys()
        changed.update(p for p in old.keys() & listing.keys() if old[p] != listing[p])
        if changed:
            self.batches.append((now, changed))
        while self.batches and self.batches[0][0] <= now - WINDOW:
            self.batches.popleft()
        count = len(set().union(*(paths for _, paths in self.batches)))
        self.change_rate = {
            "schema": "change-rate/1", "vm": self.vm, "watched_tree": self.watched_tree,
            "ts": _utc(now), "window_s": WINDOW, "file_count": count,
            "observed_s": min(WINDOW, max(0, int(now - self.observed_since))),
        }
        if now < self.cooldown_until:
            return None
        if count <= THRESHOLD:
            return None

        body = render("P-5a", "mass-change")
        self.cooldown_until = now + WINDOW
        return {
            "schema": "alert/1", "type": "mass-change", "vm": self.vm,
            "watched_tree": self.watched_tree, "detected_at": _utc(now),
            "window_s": WINDOW, "file_count": count, "trigger": "file_count>threshold",
            "policy_ref": "P-5a", "policy_text": body, "action": "abort+quarantine",
            "event_count": sum(len(paths) for _, paths in self.batches),
            "cooldown_until": _utc(self.cooldown_until),
        }
