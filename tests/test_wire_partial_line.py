import json

import pytest

from lib.wire import append_jsonl, read_jsonl


def test_partial_utf8_tail_is_invisible_until_newline(tmp_path):
    path = tmp_path / "events"
    append_jsonl(path, {"seq": 1})
    append_jsonl(path, {"seq": 2})
    with path.open("ab") as stream:
        stream.write(b'{"name":"\xe2')
    assert read_jsonl(path) == [{"seq": 1}, {"seq": 2}]
    with path.open("ab") as stream:
        stream.write(b'\x82\xac"}\n')
    assert read_jsonl(path)[-1] == {"name": "€"}


def test_complete_corruption_is_visible(tmp_path):
    path = tmp_path / "events"
    path.write_bytes(b'{"seq":\n')
    with pytest.raises(json.JSONDecodeError):
        read_jsonl(path)
