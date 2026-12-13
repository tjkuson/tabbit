"""Command-line launcher for running Tabbit on a local machine."""

import argparse
import asyncio
import contextlib
import socket
import sys
import webbrowser
from collections.abc import Sequence
from typing import Final
from typing import Self
from typing import final

import uvicorn
from starlette.middleware.trustedhost import TrustedHostMiddleware

from tabbit.asgi import app
from tabbit.config.logger import setup_logging
from tabbit.config.settings import settings
from tabbit.database.session import SessionManager

_HOST: Final = "127.0.0.1"
_DEFAULT_PORT: Final = 8224  # Fixed so that bookmarks survive a restart.
_MAX_PORT: Final = 65535


def _port(value: str) -> int:
    if not value.isdecimal() or int(value) > _MAX_PORT:
        raise argparse.ArgumentTypeError(
            f"must be a number between 0 and {_MAX_PORT}",
        )
    return int(value)


@final
class _Arguments(argparse.Namespace):
    port: int
    browser: bool

    @classmethod
    def parse(cls, argv: Sequence[str] | None) -> Self:
        parser = argparse.ArgumentParser(
            prog="tabbit",
            description="Run Tabbit on this computer and open it in a web browser.",
        )
        _ = parser.add_argument(
            "--port",
            type=_port,
            default=_DEFAULT_PORT,
            help="port to listen on, or 0 to pick a free one (default: %(default)s)",
        )
        _ = parser.add_argument(
            "--no-browser",
            dest="browser",
            action="store_false",
            help="do not open a web browser",
        )
        return parser.parse_args(argv, namespace=cls())


async def _serve(listener: socket.socket, *, open_browser: bool) -> None:
    async with SessionManager.from_settings(settings) as manager:
        await manager.create_schema()

    url = f"http://{_HOST}:{listener.getsockname()[1]}"
    print(
        f"Tabbit is running at {url}",
        f"Data directory: {settings.data_dir}",
        "Press Ctrl+C to stop.",
        sep="\n",
        flush=True,
    )

    # There is no authentication, so refuse requests that a malicious
    # website sends by pointing its own domain at this computer.
    local_app = TrustedHostMiddleware(app, allowed_hosts=[_HOST, "localhost"])
    server = uvicorn.Server(uvicorn.Config(local_app, log_config=None))
    async with asyncio.TaskGroup() as tasks:
        _ = tasks.create_task(server.serve(sockets=[listener]))
        if open_browser:
            # Text-mode browsers block until they are closed.
            _ = tasks.create_task(asyncio.to_thread(webbrowser.open, url))


def main(argv: Sequence[str] | None = None) -> int:
    """Run Tabbit locally until interrupted.

    Args:
        argv: Command-line arguments. Defaults to those of the process.

    Returns:
        The exit code of the process.
    """
    arguments = _Arguments.parse(argv)

    # Listening before doing anything else means that a second instance
    # exits without touching the data of the first, and that the browser
    # can connect before the server is ready to respond.
    try:
        listener = socket.create_server((_HOST, arguments.port))
    except OSError:
        print(
            f"Could not listen on port {arguments.port}.",
            f"If Tabbit is already running, visit http://{_HOST}:{arguments.port}. "
            "Otherwise, choose another port with --port.",
            sep="\n",
            file=sys.stderr,
        )
        return 1

    with contextlib.suppress(KeyboardInterrupt), listener:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        setup_logging()
        asyncio.run(_serve(listener, open_browser=arguments.browser))
    return 0
