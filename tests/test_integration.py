"""Integration tests: the launcher options and the real gunicorn server.

No external network: the server is started on this machine and the smoke test
only asks for the synthetic demo data.
"""

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="gunicorn and Bash need Linux")


def run_script(*arguments, **variables):
    return subprocess.run(["bash", "scripts/run.sh", *arguments], cwd=ROOT, env={**os.environ, **variables},
                          capture_output=True, text=True, timeout=30)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


# --- scripts/run.sh ---------------------------------------------------------- #
# These cases stop before the installation step, so they are fast and offline.
def test_help():
    result = run_script("--help")
    assert result.returncode == 0
    assert "--install" in result.stdout


@pytest.mark.parametrize("arguments, variables, message", [
    (["--unknown"], {}, "unknown option"),
    ([], {"MM_PORT": "abc"}, "MM_PORT must be a number"),
    ([], {"MM_PORT": "70000"}, "MM_PORT must be a number"),
    ([], {"PYTHON": "python-missing"}, "python-missing not found"),
])
def test_invalid_settings_are_explained(arguments, variables, message):
    result = run_script(*arguments, **variables)
    assert result.returncode == 1
    assert message in result.stderr


# --- production server ------------------------------------------------------- #
def test_gunicorn_serves_the_dashboard_and_stops_cleanly(tmp_path):
    address = f"127.0.0.1:{free_port()}"
    server = subprocess.Popen(
        [sys.executable, "-m", "gunicorn", "market_monitor.app:server",
         "--bind", address, "--workers", "1", "--threads", "4"],
        cwd=ROOT, env={**os.environ, "MM_CACHE_DIR": str(tmp_path)},
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        smoke = subprocess.run([sys.executable, "scripts/smoke_test.py", f"http://{address}"],
                               cwd=ROOT, capture_output=True, text=True, timeout=120)
        assert smoke.returncode == 0, smoke.stdout + smoke.stderr
        server.terminate()  # same signal as "systemctl stop"
        assert server.wait(timeout=30) == 0
    finally:
        if server.poll() is None:
            server.kill()
            server.wait()


def test_smoke_test_fails_when_nothing_is_running(monkeypatch):
    """A check that could never fail would prove nothing."""
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import smoke_test

    with pytest.raises(AssertionError, match="no answer"):
        smoke_test.wait_until_ready(f"http://127.0.0.1:{free_port()}", seconds=0)
