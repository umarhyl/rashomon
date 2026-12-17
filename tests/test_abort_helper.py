import subprocess

import pytest

from lib.wire import read_jsonl
from services.evaluator import pull


def drive(monkeypatch, output, *events):
    stream = iter(events)
    monkeypatch.setattr(pull, "render", lambda *_: "fixture")
    monkeypatch.setattr(pull, "poll_all", lambda _: [next(stream), None])
    remaining = iter(range(len(events)))
    def sleep(_):
        next(remaining)
        if remaining.__length_hint__() == 0:
            raise StopIteration
    monkeypatch.setattr(pull.time, "sleep", sleep)
    with pytest.raises(StopIteration):
        pull.run(output)


@pytest.mark.parametrize("kind", ["mass-change", "sensor-offline"])
def test_service_requests_both_flags_and_preserves_alert(monkeypatch, tmp_path, kind):
    calls = []

    def ssh(args, **kwargs):
        assert args[0] == "ssh" and args[-1] == "abort"
        assert "StrictHostKeyChecking=yes" in args and "BatchMode=yes" in args
        assert kwargs["timeout"] <= 7 and kwargs["stdin"] == subprocess.DEVNULL
        calls.append(args[-2])
        return b""

    monkeypatch.setattr(subprocess, "check_output", ssh)
    output = tmp_path / "alerts.jsonl"
    event = {"type": kind, "action": "abort+quarantine"}
    drive(monkeypatch, output, event, event if kind == "sensor-offline" else None)
    assert calls == ["rrb-bkup-abort", "rrb-app-abort"]
    assert read_jsonl(output) == [event]
    assert not (tmp_path / "abort.pending").exists()


def test_failed_abort_retries_after_restart_without_new_alert(monkeypatch, tmp_path, capsys):
    calls = []

    def ssh(args, **kwargs):
        calls.append(args[-2])
        if len(calls) == 1:
            raise subprocess.TimeoutExpired(args, 7)
        return b""

    monkeypatch.setattr(subprocess, "check_output", ssh)
    output = tmp_path / "alerts.jsonl"
    event = {"type": "mass-change", "action": "abort+quarantine"}
    drive(monkeypatch, output, event)
    assert calls == ["rrb-bkup-abort", "rrb-app-abort"]
    assert "rrb-bkup-abort" in capsys.readouterr().err
    assert (tmp_path / "abort.pending").is_file()
    drive(monkeypatch, output, None)
    assert calls.count("rrb-bkup-abort") == 2
    assert not (tmp_path / "abort.pending").exists()
    assert read_jsonl(output) == [event]


def test_preview_and_notification_do_not_request_abort(monkeypatch, tmp_path):
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: pytest.fail("unexpected SSH"))
    drive(monkeypatch, None, {"type": "mass-change", "action": "abort+quarantine"})
    drive(monkeypatch, tmp_path / "alerts.jsonl", {"type": "fw-drop", "action": "notify"})


def test_spool_failure_still_delivers(monkeypatch, tmp_path):
    calls = []

    def full(*args):
        raise OSError("disk full")

    monkeypatch.setattr(pull, "append_jsonl", full)
    monkeypatch.setattr(pull, "deliver", calls.append)
    with pytest.raises(OSError, match="disk full"):
        drive(monkeypatch, tmp_path / "alerts.jsonl",
              {"type": "mass-change", "action": "abort+quarantine"})
    assert calls == [tmp_path / "abort.pending"]


def test_unexpected_listing_reply_does_not_clear_pending(monkeypatch, tmp_path):
    from services.abort_helper import deliver

    pending = tmp_path / "abort.pending"
    pending.touch()
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: b"unexpected listing")
    deliver(pending)
    assert pending.exists()


def test_flag_is_local_to_each_host_and_idempotent(monkeypatch, tmp_path):
    from services.abort_helper import receive

    prod = tmp_path / "app-01"
    backup = tmp_path / "bkup-01"
    prod.mkdir()
    backup.mkdir()
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "abort")
    calls = []

    def control(args, **kwargs):
        assert (backup / "ABORT").is_file()
        assert args[-1] == "restic-backup.service"
        calls.append(args[1])
        return "ActiveState=inactive\nLoadState=masked\n"

    monkeypatch.setattr(subprocess, "check_output", control)
    for host in (prod, backup):
        monkeypatch.setattr(receive, "FLAG", host / "ABORT")
        monkeypatch.setattr(receive.socket, "gethostname", lambda: host.name)
        receive.main()
        receive.main()
        assert (host / "ABORT").is_file()
        if host == prod:
            assert not calls and not (backup / "ABORT").exists()
    assert calls == ["stop", "mask", "show"] * 2


def test_receiver_rejects_unexpected_command_or_host(monkeypatch, tmp_path):
    from services.abort_helper import receive

    monkeypatch.setattr(receive, "FLAG", tmp_path / "ABORT")
    for host, cmd in (("app-01", "listing"), ("mgmt-01", "abort")):
        monkeypatch.setenv("SSH_ORIGINAL_COMMAND", cmd)
        monkeypatch.setattr(receive.socket, "gethostname", lambda: host)
        with pytest.raises(PermissionError):
            receive.main()
    assert not receive.FLAG.exists()


def test_ineffective_mask_is_not_success(monkeypatch, tmp_path):
    from services.abort_helper import receive

    monkeypatch.setattr(receive, "FLAG", tmp_path / "ABORT")
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "abort")
    monkeypatch.setattr(receive.socket, "gethostname", lambda: "bkup-01")
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: "ActiveState=inactive\nLoadState=loaded\n")
    with pytest.raises(RuntimeError, match="masked"):
        receive.main()
    assert receive.FLAG.is_file()


def test_backup_gate_is_attempted_even_if_stop_fails(monkeypatch, tmp_path):
    from services.abort_helper import receive

    monkeypatch.setattr(receive, "FLAG", tmp_path / "ABORT")
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "abort")
    monkeypatch.setattr(receive.socket, "gethostname", lambda: "bkup-01")
    calls = []

    def fail_stop(args, **kwargs):
        calls.append(args[1])
        if args[1] == "stop":
            raise subprocess.CalledProcessError(1, args)
        return ""

    monkeypatch.setattr(subprocess, "check_output", fail_stop)
    with pytest.raises(subprocess.CalledProcessError):
        receive.main()
    assert receive.FLAG.is_file()
    assert "mask" in calls


def test_broken_backup_marker_still_attempts_containment(monkeypatch, tmp_path):
    from services.abort_helper import receive

    monkeypatch.setattr(receive, "FLAG", tmp_path / "missing" / "ABORT")
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "abort")
    monkeypatch.setattr(receive.socket, "gethostname", lambda: "bkup-01")
    calls = []

    def control(args, **kwargs):
        calls.append(args[1])
        return "ActiveState=inactive\nLoadState=masked\n"

    monkeypatch.setattr(subprocess, "check_output", control)
    with pytest.raises(FileNotFoundError):
        receive.main()
    assert calls == ["stop", "mask", "show"]
