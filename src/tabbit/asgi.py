import http
from pathlib import Path
from typing import Final

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError

from tabbit.http.api.root import api_router
from tabbit.http.exception_handlers import integrity_error_handler
from tabbit.http.exception_handlers import not_found_handler
from tabbit.http.root import root_router
from tabbit.http.views.root import views_router

_VIEWS_DIR: Final = Path(__file__).parent / "http" / "views"
_STATIC_DIR: Final = _VIEWS_DIR / "static"


def setup_app() -> FastAPI:
    """Configure and initialize the ASGI application.

    Returns:
        An ASGI application.
    """
    app = FastAPI(
        title="Tabbit",
        exception_handlers={
            http.HTTPStatus.NOT_FOUND: not_found_handler,
            IntegrityError: integrity_error_handler,
        },
    )

    app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")

    app.include_router(root_router)
    app.include_router(api_router)
    app.include_router(views_router)

    return app


app: Final = setup_app()
