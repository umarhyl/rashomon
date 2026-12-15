import os
import subprocess
from pathlib import Path

import pytest


SCRIPT = Path("services/abort_helper/abort-shell").resolve()


def test_abort_sshd_requires_restricted_key_and_no_forwarding():
    config = Path("services/abort_helper/sshd_config").read_text()
    assert "Match User rrb-abort" in config
    assert "AuthorizedKeysFile /etc/ssh/authorized_keys/%u" in config
    assert "AuthenticationMethods publickey" in config
    assert "ForceCommand /usr/local/sbin/rrb-abort-shell" in config
    assert "AllowTcpForwarding no" in config and "PermitTTY no" in config


@pytest.mark.parametrize("command", ["", "id", "abort extra", "listing"])
def test_abort_shell_rejects_other_requests(command):
    assert SCRIPT.is_file()
    env = dict(os.environ, SSH_ORIGINAL_COMMAND=command)
    result = subprocess.run(["sh", str(SCRIPT), "-c", "/usr/local/sbin/rrb-abort-shell"],
                            env=env, capture_output=True)
    assert result.returncode != 0
    assert result.stdout == b""


def test_abort_shell_rejects_interactive_invocation():
    assert SCRIPT.is_file()
    env = dict(os.environ, SSH_ORIGINAL_COMMAND="abort")
    result = subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True)
    assert result.returncode != 0
    assert result.stdout == b""
