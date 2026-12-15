"""Run python -m tools.touch_spammer --n 300 --w 600 with a virtual clock."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from services.evaluator import Evaluator


def simulate(n: int, w: int):
    """Spread n new fixture files over w seconds, sampling every 30 seconds."""
    if n < 1 or w < 1:
        raise ValueError("n and w must be positive")
    evaluator = Evaluator("app-01", "/srv/pubfiles")
    evaluator.observe({}, 0)
    with TemporaryDirectory() as directory:
        root = Path(directory)
        created = 0
        for end in range(30, w + 30, 30):
            now = min(end, w)
            target = n * now // w
            for i in range(created, target):
                (root / str(i)).touch()
            created = target
            listing = {p.name: p.stat().st_mtime_ns for p in root.iterdir()}
            alert = evaluator.observe(listing, now)
            if alert:
                yield alert


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=300)
    parser.add_argument("--w", type=int, default=600)
    args = parser.parse_args()
    for record in simulate(args.n, args.w):
        print(json.dumps(record))
