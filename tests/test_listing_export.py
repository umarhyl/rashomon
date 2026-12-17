import os
import subprocess
from pathlib import Path

import pytest


SCRIPT = Path("services/evaluator/listing-shell").resolve()
DB_SCRIPT = Path("services/evaluator/db-listing-shell").resolve()


def test_listing_sshd_requires_restricted_key_and_no_forwarding():
    config = Path("services/evaluator/sshd_config").read_text()
    assert "Match User rrb-listing" in config
    assert "AuthorizedKeysFile /etc/ssh/authorized_keys/%u" in config
    assert "AuthenticationMethods publickey" in config
    assert "ForceCommand /usr/local/sbin/rrb-listing-shell" in config
    assert "AllowTcpForwarding no" in config and "PermitTTY no" in config


@pytest.mark.parametrize("command", ["", "id", "listing extra", "abort"])
def test_listing_shell_rejects_other_requests(command):
    assert SCRIPT.is_file()
    env = dict(os.environ, SSH_ORIGINAL_COMMAND=command)
    result = subprocess.run(["sh", str(SCRIPT), "-c", "/usr/local/sbin/rrb-listing-shell"],
                            env=env, capture_output=True)
    assert result.returncode != 0
    assert result.stdout == b""


def test_listing_shell_rejects_interactive_invocation():
    assert SCRIPT.is_file()
    env = dict(os.environ, SSH_ORIGINAL_COMMAND="listing")
    result = subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True)
    assert result.returncode != 0
    assert result.stdout == b""


def test_db_listing_is_fixed_to_dump_tree_and_rejects_other_commands():
    content = DB_SCRIPT.read_text()
    assert "/srv/dbdumps" in content and "/srv/pubfiles" not in content
    env = dict(os.environ, SSH_ORIGINAL_COMMAND="id")
    result = subprocess.run(["sh", str(DB_SCRIPT), "-c", "/usr/local/sbin/rrb-listing-shell"],
                            env=env, capture_output=True)
    assert result.returncode != 0 and result.stdout == b""
