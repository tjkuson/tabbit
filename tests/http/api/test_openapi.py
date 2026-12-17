from inline_snapshot import external_file

from tabbit.testing import http_client


def test_api_description_is_saved() -> None:
    """The saved copy shows reviewers what a change does to the API.

    Run this test with `--inline-snapshot=fix` to update it.
    """
    with http_client() as client:
        document = client.get("/openapi.json").json()

    assert document == external_file("openapi.json")
