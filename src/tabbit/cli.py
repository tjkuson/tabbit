"""Command-line launcher for running Tabbit on a local machine."""

import argparse
import asyncio
import socket
import sys
import webbrowser
from collections.abc import Sequence
from typing import Self
from typing import final

import uvicorn
from starlette.middleware.trustedhost import TrustedHostMiddleware

from tabbit.asgi import app
from tabbit.config.logger import setup_logging
from tabbit.config.settings import settings
from tabbit.database.session import TabbitDatabaseVersionError
from tabbit.database.session import create_schema
from tabbit.database.session import open_engine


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
        parser.add_argument(
            "--port",
            type=int,
            default=8224,
            help="port to listen on, or 0 to pick a free one (default: %(default)s)",
        )
        parser.add_argument(
            "--browser",
            action=argparse.BooleanOptionalAction,
            default=True,
            help="open Tabbit in a web browser (default: %(default)s)",
        )
        arguments = parser.parse_args(argv, namespace=cls())
        highest_port = 65535
        if not 0 <= arguments.port <= highest_port:
            parser.error(f"port must be between 0 and {highest_port}")
        return arguments


async def _serve(
    config: uvicorn.Config,
    listener: socket.socket,
    *,
    open_browser: bool,
) -> None:
    async with open_engine(settings.database_url) as engine:
        await create_schema(engine)

    host, port = listener.getsockname()
    url = f"http://{host}:{port}"
    print(
        f"Tabbit is running at {url}",
        f"Data directory: {settings.data_dir.resolve()}",
        "Press Ctrl+C to stop.",
        sep="\n",
        flush=True,
    )

    server = uvicorn.Server(config)
    async with asyncio.TaskGroup() as tg:
        tg.create_task(server.serve(sockets=[listener]))
        if open_browser:
            # Some browsers block until they are closed.
            tg.create_task(asyncio.to_thread(webbrowser.open, url))


def main(argv: Sequence[str] | None = None) -> int:
    """Run Tabbit locally until interrupted."""
    arguments = _Arguments.parse(argv)
    host = "127.0.0.1"

    # Claim the port before touching any data, in case Tabbit is already running.
    try:
        listener = socket.create_server((host, arguments.port))
    except OSError as exc:
        print(
            f"Could not start Tabbit: {exc.strerror}.",
            f"If Tabbit is already running, visit http://{host}:{arguments.port}. "
            "Otherwise, choose another port with --port.",
            sep="\n",
            file=sys.stderr,
        )
        return 1

    with listener:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        setup_logging()
        # Without authentication, DNS rebinding would let websites reach Tabbit.
        local_app = TrustedHostMiddleware(app, allowed_hosts=[host, "localhost"])
        config = uvicorn.Config(local_app, log_config=None)
        try:
            asyncio.run(
                _serve(config, listener, open_browser=arguments.browser),
                loop_factory=config.get_loop_factory(),
            )
        except KeyboardInterrupt:
            print("Tabbit has stopped.")
        except TabbitDatabaseVersionError:
            print(
                "Could not start Tabbit: its data was saved by a different version.",
                "To start again with no data, move this directory somewhere else: "
                f"{settings.data_dir.resolve()}",
                sep="\n",
                file=sys.stderr,
            )
            return 1
    return 0
