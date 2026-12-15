import subprocess

import pytest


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
