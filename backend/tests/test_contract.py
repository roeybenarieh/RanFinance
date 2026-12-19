from portal.export_openapi import CONTRACT_PATH, render


def test_committed_openapi_contract_matches_the_implemented_api() -> None:
    assert CONTRACT_PATH.read_text() == render(), (
        "The API changed. Run `uv run python -m portal.export_openapi` and commit openapi.json."
    )


def test_every_documented_operation_is_under_the_versioned_base_path() -> None:
    import json

    paths = json.loads(render())["paths"]
    assert paths and all(path.startswith("/api/v1/") for path in paths)
