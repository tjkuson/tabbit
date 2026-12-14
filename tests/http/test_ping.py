import http

from tabbit.testing import http_client


def test_ping() -> None:
    with http_client() as client:
        response = client.get("/ping")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == "ready"
