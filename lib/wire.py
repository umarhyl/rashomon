# lib/wire.py — JSONL append (O_APPEND, fdatasync), atomic tmp+rename publish,
# partial-line-safe reader. Used by every producer/consumer pair.
# TODO (M3, C0): implement + tests (test_wire_partial_line.py, test_atomic_publish.py).


def append_jsonl(path: str, record: dict) -> None:
    raise NotImplementedError("C0 contract")


def atomic_publish(path: str, data: str) -> None:
    raise NotImplementedError("C0 contract")


def read_jsonl(path: str) -> list[dict]:
    raise NotImplementedError("C0 contract — skips partial trailing lines")
