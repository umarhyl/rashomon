import os

import pytest

from lib.wire import atomic_publish


def test_atomic_publish(tmp_path, monkeypatch):
    path = tmp_path / "snapshot"
    atomic_publish(path, "old")

    def fail_replace(src, dst):
        assert path.read_bytes() == b"old"
        raise OSError("replace failed")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_replace)
        with pytest.raises(OSError, match="replace failed"):
            atomic_publish(path, "new")
    assert list(tmp_path.iterdir()) == [path]
    assert path.read_bytes() == b"old"
    atomic_publish(path, "new")
    assert path.read_bytes() == b"new"
