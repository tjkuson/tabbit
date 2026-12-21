import http

from fastapi import FastAPI

from tabbit.database.models import Team
from tabbit.database.session import SessionDep
from tabbit.testing import http_client


def test_response_waits_for_the_changes_to_be_saved() -> None:
    """A request whose changes cannot be saved does not report that they were.

    Input is checked before it is stored, so a change that the database refuses is a
    bug, and the request is answered as one.
    """
    with http_client(raise_server_exceptions=False) as client:
        assert isinstance(client.app, FastAPI)

        @client.app.post("/api/v1/unsaved")
        async def add_team_without_tournament(session: SessionDep) -> None:
            session.add(Team(name="Manchester A", tournament_id=1))

        response = client.post("/api/v1/unsaved")

    assert response.status_code == http.HTTPStatus.INTERNAL_SERVER_ERROR
