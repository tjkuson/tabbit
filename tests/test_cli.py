import http
import os
import signal
import socket
import subprocess
import sys
import threading
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

from tabbit.cli import main


def _environment(data_dir: Path) -> dict[str, str]:
    """Build an environment that cannot reach the developer's own data."""
    inherited = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("TABBIT_")
    }
    return inherited | {"TABBIT_DATA_DIR": str(data_dir), "BROWSER": "echo"}


@contextmanager
def _launch(
    data_dir: Path,
    *arguments: str,
    cwd: Path | None = None,
) -> Generator[tuple[str, list[str]]]:
    """Run the launcher, then interrupt it.

    Yields its URL and a list that receives the lines it printed after the
    URL, once it has exited.
    """
    with subprocess.Popen(  # noqa: S603  # The command is our own.
        [sys.executable, "-m", "tabbit", "--port", "0", *arguments],
        cwd=cwd,
        env=_environment(data_dir),
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        # Waiting for output that never arrives should fail, not hang.
        watchdog = threading.Timer(30, process.kill)
        watchdog.start()
        assert process.stdout is not None
        output: list[str] = []
        try:
            first_line = process.stdout.readline()
            assert "http://" in first_line
            yield first_line.split()[-1], output
        finally:
            process.send_signal(signal.SIGINT)
            output.extend(process.stdout)
            _ = process.wait()
            watchdog.cancel()
    assert process.returncode == 0


def test_first_launch_serves_home_page(tmp_path: Path) -> None:
    """A missing data directory and database are created on launch.

    New users can start Tabbit without a setup step.
    """
    with _launch(tmp_path / "new" / "directory", "--no-browser") as (url, _):
        assert httpx.get(url).status_code == http.HTTPStatus.OK


def test_tournament_survives_restart(tmp_path: Path) -> None:
    """Tournaments outlive the process that created them.

    Stopping Tabbit in the middle of a competition must not lose data.
    """
    with _launch(tmp_path, "--no-browser") as (url, _):
        _ = httpx.post(
            f"{url}/api/v1/tournaments/create",
            json={"name": "Oxford IV", "abbreviation": None},
        ).raise_for_status()

    with _launch(tmp_path, "--no-browser") as (url, _):
        assert "Oxford IV" in httpx.get(url).text


def test_working_directory_is_irrelevant(tmp_path: Path) -> None:
    """Files in the working directory are neither read nor created.

    Users launch Tabbit from wherever their terminal happens to be, which
    may be a project with a `.env` file of its own.
    """
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    dotenv = cwd / ".env"
    _ = dotenv.write_text("TABBIT_DATABASE_URL=invalid\n")

    with _launch(tmp_path / "data", "--no-browser", cwd=cwd) as (url, _):
        assert httpx.get(url).status_code == http.HTTPStatus.OK

    assert list(cwd.iterdir()) == [dotenv]


def test_opens_browser(tmp_path: Path) -> None:
    """The browser opens at the port that the server is listening on.

    This differs from the requested port when that is 0, which leaves the
    choice to the operating system.
    """
    with _launch(tmp_path) as (url, output):
        _ = httpx.get(url)
    # The stand-in browser prints the URL that it is given.
    assert f"{url}\n" in output


def test_no_browser(tmp_path: Path) -> None:
    """The browser stays closed on request.

    Users may want the page in a browser other than their default one.
    """
    with _launch(tmp_path, "--no-browser") as (url, output):
        _ = httpx.get(url)
    assert f"{url}\n" not in output


def test_rejects_foreign_host(tmp_path: Path) -> None:
    """Requests addressed to another domain are refused.

    This prevents DNS rebinding, where a website points its own domain at
    this computer to reach Tabbit, which has no authentication.
    """
    with _launch(tmp_path, "--no-browser") as (url, _):
        response = httpx.get(url, headers={"Host": "attacker.example"})
        assert response.status_code == http.HTTPStatus.BAD_REQUEST


def test_port_in_use(tmp_path: Path) -> None:
    """A taken port stops the launch before any data is touched.

    The port is most likely taken by another instance of Tabbit, whose
    data must not change underneath it.
    """
    data_dir = tmp_path / "data"
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        result = subprocess.run(  # noqa: S603  # The command is our own.
            [sys.executable, "-m", "tabbit", "--port", str(port)],
            env=_environment(data_dir),
            capture_output=True,
            check=False,
            text=True,
            timeout=30,
        )
    assert result.returncode == 1
    assert f"Could not listen on port {port}" in result.stderr
    assert not data_dir.exists()


@pytest.mark.parametrize("port", ["65536", "-1", "abc"])
def test_impossible_port(port: str, capsys: pytest.CaptureFixture[str]) -> None:
    """An impossible port is answered with the range of possible ones.

    Tab directors need to know what to type instead, not why parsing the
    port or opening a socket failed.
    """
    with pytest.raises(SystemExit):
        main(["--port", port])
    assert "must be a number between 0 and 65535" in capsys.readouterr().err
