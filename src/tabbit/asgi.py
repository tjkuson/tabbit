from pathlib import Path
from typing import Final

from fastapi import Depends
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException

from tabbit.http.api.problems import RefusalError
from tabbit.http.api.root import api_router
from tabbit.http.exception_handlers import http_error_handler
from tabbit.http.exception_handlers import integrity_error_handler
from tabbit.http.exception_handlers import refusal_handler
from tabbit.http.exception_handlers import validation_error_handler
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
            HTTPException: http_error_handler,
            IntegrityError: integrity_error_handler,
            RefusalError: refusal_handler,
            RequestValidationError: validation_error_handler,
        },
    )

    static_dir = Path(__file__).parent / "http" / "views" / "static"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    app.include_router(root_router)
    app.include_router(api_router)
    app.include_router(views_router)

    return app


app: Final = setup_app()
