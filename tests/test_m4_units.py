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
    assert service["WorkingDirectory"] == "/opt/rrb-m4"
    assert service["ExecStart"] == "/opt/rrb-m4/.venv/bin/python -m dash.puller"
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
    assert service["WorkingDirectory"] == "/opt/rrb-m4"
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


def test_dashboard_is_not_exposed_without_auth_proxy():
    service = _load("dashboard.service")["Service"]
    assert "--bind 127.0.0.1:8443" in service["ExecStart"]
    assert "HOME=/tmp" in service["Environment"]


def test_puller_has_time_for_all_remote_fetches():
    from dash.puller import SftpSource, SNAPSHOT_CANDIDATES
    timeout = SftpSource().timeout
    attempts = sum(map(len, SNAPSHOT_CANDIDATES.values())) + 1
    service_timeout = int(_load("puller.service")["Service"]["TimeoutStartSec"].removesuffix("s"))
    assert service_timeout > attempts * timeout
