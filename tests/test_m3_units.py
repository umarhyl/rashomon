from configparser import ConfigParser
from pathlib import Path

import pytest


def load(name):
    # systemd allows one LoadCredential entry per identity.
    unit = ConfigParser(interpolation=None, strict=False)
    unit.read(Path("services/units") / name)
    return unit


def test_firewall_uses_unit_credential_and_pinned_host():
    service = load("poller-fwjournald.service")["Service"]
    assert service["LoadCredential"] == "fwjournal:/etc/rrb/keys/fwjournal"
    config = Path("services/poller_fwjournald/deploy/ssh_config").read_text()
    assert "Host rrb-fw-journal" in config
    assert "User fwjournal" in config
    assert "IdentityFile ${CREDENTIALS_DIRECTORY}/fwjournal" in config
    assert "StrictHostKeyChecking yes" in config
    assert "UserKnownHostsFile /etc/rrb/fw_known_hosts" in config


def test_azure_uses_private_runtime_identity_context():
    service = load("poller-azactivity.service")["Service"]
    assert service["RuntimeDirectory"] == "rrb-azactivity"
    assert "AZURE_CONFIG_DIR=/run/rrb-azactivity" in service["Environment"]
    assert service["ExecStartPre"] == "/usr/bin/az login --identity --only-show-errors -o none"


def test_evaluator_uses_separate_abort_credentials():
    unit = Path("services/units/evaluator.service").read_text()
    config = Path("services/abort_helper/ssh_config").read_text()
    for host in ("app", "bkup"):
        assert f"LoadCredential={host}-abort:/etc/rrb/keys/{host}-abort" in unit
        assert f"Host rrb-{host}-abort" in config
        assert f"IdentityFile ${{CREDENTIALS_DIRECTORY}}/{host}-abort" in config
    assert "StrictHostKeyChecking yes" in config
    assert "UserKnownHostsFile /etc/rrb/abort_known_hosts" in config


def test_backup_abort_key_has_fixed_root_command():
    config = Path("services/abort_helper/ssh_config").read_text()
    backup = config.split("Host rrb-bkup-abort\n", 1)[1].split("\nHost ", 1)[0]
    assert "User root" in backup
    key = Path("services/abort_helper/backup-authorized-keys.template").read_text()
    assert 'restrict,from="10.12.90.5",command="/usr/bin/python3 -I /usr/local/libexec/rrb-abort-receiver.py"' in key


def test_evaluator_listing_uses_separate_credential_and_pinned_host():
    service = Path("services/units/evaluator.service").read_text()
    config = Path("services/evaluator/ssh_config").read_text()
    assert "LoadCredential=app-listing:/etc/rrb/keys/app-listing" in service
    assert "LoadCredential=db-listing:/etc/rrb/keys/db-listing" in service
    assert "Host rrb-app-listing" in config
    assert "Host rrb-db-listing" in config
    assert "${CREDENTIALS_DIRECTORY}/db-listing" in config
    assert "IdentityFile ${CREDENTIALS_DIRECTORY}/app-listing" in config
    assert "StrictHostKeyChecking yes" in config
    assert "UserKnownHostsFile /etc/rrb/app_known_hosts" in config


@pytest.mark.parametrize("name,module,filename", [
    ("evaluator", "evaluator.pull", "alerts.jsonl"),
    ("poller-fwjournald", "poller_fwjournald", "fw.jsonl"),
    ("poller-azactivity", "poller_azactivity", "azure.jsonl"),
])
def test_m3_units(name, module, filename):
    service = load(name + ".service")["Service"]
    assert service["User"] == "rrb-m3"
    assert service["NoNewPrivileges"] == "yes"
    assert service["StateDirectory"] == "rrb-m3"
    assert service["WorkingDirectory"] == "/opt/rashomon"
    assert service["ExecStart"] == f"/usr/bin/python3 -m services.{module} /var/lib/rrb-m3/{filename}"
    if name == "evaluator":
        assert service["Restart"] == "on-failure"
    else:
        assert service["Type"] == "oneshot"
        timer = load(name + ".timer")
        assert timer["Timer"]["OnUnitActiveSec"] == "30s"
        assert timer["Install"]["WantedBy"] == "timers.target"


def test_evaluator_service_refuses_placeholder_policy(tmp_path, monkeypatch):
    from services.evaluator import pull

    monkeypatch.setattr(pull, "render", lambda *_: "PENDING D0")
    monkeypatch.setattr(pull, "poll", lambda *_: pytest.fail("polled before policy check"))
    with pytest.raises(RuntimeError, match="policy"):
        pull.run(tmp_path / "alerts.jsonl")


def test_evaluator_service_spools_one_alert_per_outage(tmp_path, monkeypatch):
    from lib.wire import read_jsonl
    from services.evaluator import pull

    path = tmp_path / "alerts.jsonl"
    alert = {"type": "sensor-offline"}
    events = iter([alert, alert, None, alert])
    monkeypatch.setattr(pull, "render", lambda *_: "fixture")
    monkeypatch.setattr(pull, "poll", lambda ev: next(events) if ev.vm == "app-01" else None)
    monkeypatch.setattr(pull.time, "sleep", lambda _: None)
    with pytest.raises(StopIteration):
        pull.run(path)
    assert read_jsonl(path) == [alert, alert]


def test_outages_are_deduplicated_per_host(tmp_path, monkeypatch):
    from lib.wire import read_jsonl
    from services.evaluator import pull

    app = {"type": "sensor-offline", "vm": "app-01"}
    db = {"type": "sensor-offline", "vm": "db-01"}
    cycles = iter([[app, None], [app, db], [None, db], [app, None]])
    monkeypatch.setattr(pull, "render", lambda *_: "fixture")
    monkeypatch.setattr(pull, "poll_all", lambda _: next(cycles))
    monkeypatch.setattr(pull.time, "sleep", lambda _: None)
    output = tmp_path / "alerts.jsonl"
    with pytest.raises(StopIteration):
        pull.run(output)
    assert [row["vm"] for row in read_jsonl(output)] == ["app-01", "db-01", "app-01"]
