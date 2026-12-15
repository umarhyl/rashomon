# lib/wire.py — JSONL append (O_APPEND, fdatasync), atomic tmp+rename publish,
# partial-line-safe reader. Used by every producer/consumer pair.
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def append_jsonl(path: str, record: dict) -> None:
    line = json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n"
    with open(path, "ab") as stream:
        stream.write(line.encode("utf-8"))
        stream.flush()
        getattr(os, "fdatasync", os.fsync)(stream.fileno())


def atomic_publish(path: str, data: str) -> None:
    tmp = NamedTemporaryFile(dir=Path(path).parent, delete=False)
    try:
        with tmp:
            tmp.write(data.encode("utf-8"))
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def read_jsonl(path: str) -> list[dict]:
    with open(path, "rb") as stream:
        return [json.loads(line) for line in stream if line.endswith(b"\n")]
