import contextlib
import http
import os
import signal
import socket
import sqlite3
import subprocess
import sys
from collections.abc import Generator
from pathlib import Path

import httpx2
import pytest

from tabbit.cli import main


@contextlib.contextmanager
def _launch(data_dir: Path, *options: str) -> Generator[str]:
    """Run Tabbit, yield its URL, press Ctrl+C, then print the rest of its output."""
    with subprocess.Popen(
        [sys.executable, "-m", "tabbit", "--port", "0", *options],
        env=os.environ | {"TABBIT_DATA_DIR": str(data_dir), "BROWSER": "echo"},
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        assert process.stdout is not None
        try:
            yield process.stdout.readline().split()[-1]
        finally:
            process.send_signal(signal.SIGINT)
            print(process.stdout.read())
    assert process.returncode == 0


def test_tournament_survives_restart(tmp_path: Path) -> None:
    """Tournaments are still there the next time that Tabbit is launched."""
    data_dir = tmp_path / "new" / "directory"
    with _launch(data_dir, "--no-browser") as url:
        httpx2.post(
            f"{url}/api/v1/tournaments/create",
            json={"name": "Oxford IV", "slug": "oxfordiv"},
        )
    with _launch(data_dir, "--no-browser") as url:
        response = httpx2.get(url)
    assert "Oxford IV" in response.text


@pytest.mark.parametrize(("options", "opens"), [([], True), (["--no-browser"], False)])
def test_opens_browser(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    options: list[str],
    *,
    opens: bool,
) -> None:
    """The browser opens at the port that is listened on, unless disabled."""
    with _launch(tmp_path, *options) as url:
        httpx2.get(url)
    # The stand-in browser prints the URL that it is given.
    assert (url in capsys.readouterr().out) is opens


def test_rejects_foreign_host(tmp_path: Path) -> None:
    """Requests addressed to another domain are refused.

    This prevents DNS rebinding, where a website points its own domain at
    this computer to reach Tabbit, which has no authentication.
    """
    with _launch(tmp_path, "--no-browser") as url:
        response = httpx2.get(url, headers={"Host": "attacker.example"})
    assert response.status_code == http.HTTPStatus.BAD_REQUEST


def test_port_in_use(tmp_path: Path) -> None:
    """A taken port stops the launch before any data is touched."""
    data_dir = tmp_path / "data"
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        result = subprocess.run(
            [sys.executable, "-m", "tabbit", "--port", str(port)],
            capture_output=True,
            check=False,
            env=os.environ | {"TABBIT_DATA_DIR": str(data_dir)},
            text=True,
        )
    assert result.returncode == 1
    assert "Could not start Tabbit" in result.stderr
    assert not data_dir.exists()


def test_database_from_another_version_is_refused(tmp_path: Path) -> None:
    """Data that this version cannot use stops the launch."""
    with contextlib.closing(sqlite3.connect(tmp_path / "tabbit.db")) as database:
        database.execute("CREATE TABLE tournament (id INTEGER PRIMARY KEY, name TEXT)")
    result = subprocess.run(
        [sys.executable, "-m", "tabbit", "--port", "0", "--no-browser"],
        capture_output=True,
        check=False,
        env=os.environ | {"TABBIT_DATA_DIR": str(tmp_path)},
        text=True,
        timeout=30,
    )
    assert result.returncode == 1
    assert "saved by a different version" in result.stderr


def test_impossible_port(capsys: pytest.CaptureFixture[str]) -> None:
    """An impossible port is answered with the range of possible ones."""
    with pytest.raises(SystemExit):
        main(["--port", "65536"])
    assert "port must be between 0 and 65535" in capsys.readouterr().err
