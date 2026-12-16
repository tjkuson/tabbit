import http
from pathlib import Path
from typing import Final

from fastapi import Depends
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError

from tabbit.http.api.root import api_router
from tabbit.http.exception_handlers import integrity_error_handler
from tabbit.http.exception_handlers import not_found_handler
from tabbit.http.origin import require_same_origin
from tabbit.http.root import root_router
from tabbit.http.views.root import views_router


def setup_app() -> FastAPI:
    """Configure and initialize the ASGI application.

    Returns:
        An ASGI application.
    """
    app = FastAPI(
        title="Tabbit",
        dependencies=[Depends(require_same_origin)],
        exception_handlers={
            http.HTTPStatus.NOT_FOUND: not_found_handler,
            IntegrityError: integrity_error_handler,
        },
    )

    static_dir = Path(__file__).parent / "http" / "views" / "static"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    app.include_router(root_router)
    app.include_router(api_router)
    app.include_router(views_router)

    return app


app: Final = setup_app()
