"""M4 systemd unit and deployment layout tests."""
from __future__ import annotations

from configparser import ConfigParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    unit = ConfigParser(interpolation=None, strict=False)
    unit.read(ROOT / "services" / "units" / name)
    return unit


def test_puller_unit_is_least_privilege_oneshot_with_timer():
    service = _load("puller.service")["Service"]
    assert service["User"] == "dashsvc"
    assert service["Type"] == "oneshot"
    assert service["WorkingDirectory"] == "/opt/rashomon"
    assert service["ExecStart"] == "/usr/bin/python3 -m dash.puller"
    assert service["NoNewPrivileges"] == "yes"
    assert service["ProtectSystem"] == "strict"
    assert "rrb-m3" in service["SupplementaryGroups"]
    timer = _load("puller.timer")["Timer"]
    assert timer["Unit"] == "puller.service"
    assert timer["OnUnitActiveSec"] == "15s"
    assert _load("puller.timer")["Install"]["WantedBy"] == "timers.target"


def test_dashboard_unit_serves_gunicorn_tls_8443_as_dashsvc():
    service = _load("dashboard.service")["Service"]
    assert service["User"] == "dashsvc"
    assert service["WorkingDirectory"] == "/opt/rashomon"
    exec_start = service["ExecStart"]
    assert "gunicorn" in exec_start
    assert "--bind" in exec_start and "8443" in exec_start
    assert "--certfile" in exec_start and "--keyfile" in exec_start
    assert "dash.app:app" in exec_start
    assert service["Environment"].find("RRB_DATA_ROOT=/var/lib/rrb") != -1
    assert service["ProtectSystem"] == "strict"
    assert service["NoNewPrivileges"] == "yes"


def test_requirements_file_lists_runtime_deps():
    reqs = (ROOT / "dash" / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "flask" in reqs
    assert "gunicorn" in reqs
    assert "jsonschema" in reqs
