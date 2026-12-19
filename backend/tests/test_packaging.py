from importlib.metadata import requires


def test_backend_package_keeps_the_pinned_hike_source_in_its_metadata() -> None:
    dependencies = requires("customer-portal-backend")
    assert dependencies is not None
    assert any(
        "ihike" in dependency
        and "git+https://github.com/roeybenarieh/hike" in dependency
        and "0464746846643c1b3ebe5fa089c339ff9c4269af" in dependency
        for dependency in dependencies
    )
