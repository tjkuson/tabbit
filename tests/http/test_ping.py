import http

import pytest

from tabbit.testing import http_client


@pytest.mark.asyncio
async def test_ping() -> None:
    async with http_client() as client:
        response = await client.get("/ping")
        assert response.status_code == http.HTTPStatus.OK
        assert response.json() == "ready"
