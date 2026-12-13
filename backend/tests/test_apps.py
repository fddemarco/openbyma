"""The admin app and the user app share no routes and import none of each other's code."""

import ast
import pathlib

import pytest

APP_DIR = pathlib.Path(__file__).resolve().parents[1] / "app"

# The packages that hold users' data and the code that reads or changes it.
USER_DATA = {"app.users", "app.holdings", "app.alerts", "app.strategies", "app.summary"}
USER_DATA |= {"app.instruments", "app.portfolio", "app.user_api"}
# The packages that load data, rebuild it or publish it.
ADMIN_ONLY = {"app.admin_api", "app.etl", "app.transform", "app.schedule"}


def imported(package: str) -> set[str]:
    """Every ``app.*`` module or package imported anywhere under ``app/<package>``."""
    found: set[str] = set()
    for path in (APP_DIR / package).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                found |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                found |= {f"{node.module}.{alias.name}" for alias in node.names}
                found.add(node.module)
    return {name for name in found if name.startswith("app.")}


def reaches(names: set[str], packages: set[str]) -> set[str]:
    return {name for name in names if any(name == p or name.startswith(p + ".") for p in packages)}


def test_the_admin_app_never_touches_users_data() -> None:
    assert reaches(imported("admin_api"), USER_DATA) == set()


def test_the_user_app_never_loads_or_publishes_data() -> None:
    assert reaches(imported("user_api"), ADMIN_ONLY) == set()


@pytest.mark.parametrize("package", ["web", "identity"])
def test_shared_plumbing_belongs_to_neither_app(package: str) -> None:
    assert reaches(imported(package), {"app.admin_api", "app.user_api"}) == set()
