from src.excel_reporting import __version__


def test_package_version_matches_active_development_milestone() -> None:
    assert __version__ == "0.4.0.dev0"
