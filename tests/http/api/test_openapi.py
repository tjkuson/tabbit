from inline_snapshot import external_file

from tabbit.testing import http_client


def test_api_description_is_saved() -> None:
    """The saved copy shows reviewers what a change does to the API.

    Run this test with `--inline-snapshot=fix` to update it.
    """
    with http_client() as client:
        document = client.get("/openapi.json").json()

    assert document == external_file("openapi.json")


def test_positions_of_each_format_can_be_told_apart_by_their_names() -> None:
    """Teams in an edited draw are read by the names of their positions alone.

    Formats whose positions have the same names have to share one type for them.
    """
    with http_client() as client:
        schemas = client.get("/openapi.json").json()["components"]["schemas"]

    kinds = [kind["$ref"].split("/")[-1] for kind in schemas["TeamIds"]["oneOf"]]
    names = {frozenset(schemas[kind]["properties"]) for kind in kinds}
    assert len(names) == len(kinds)
