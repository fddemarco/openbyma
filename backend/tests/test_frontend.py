import pathlib
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app import db, storage, warehouse
from app.config import get_settings


@pytest.fixture
def served(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<div id=app></div>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (dist / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("outside")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("STATIC_DIR", str(dist))
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    warehouse.close()

    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client
    warehouse.close()
    get_settings.cache_clear()
    db.get_engine.cache_clear()


def test_built_frontend_is_served_next_to_the_api(served: TestClient) -> None:
    assert served.get("/api/health").json() == {"status": "ok"}
    assert served.get("/assets/app.js").text == "console.log(1)"
    assert served.get("/favicon.svg").text == "<svg/>"
    for path in ("/", "/indicators/GGAL", "/calendar"):
        assert served.get(path).text == "<div id=app></div>"


def test_unknown_api_paths_stay_404_and_files_outside_dist_are_not_served(
    served: TestClient,
) -> None:
    assert served.get("/api/nope").status_code == 404
    assert served.get("/../secret.txt").text == "<div id=app></div>"
    assert served.get("/%2e%2e/secret.txt").text == "<div id=app></div>"


def test_restore_on_startup_without_a_snapshot_store_fails_fast(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RESTORE_ON_STARTUP", "true")
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    from app.main import create_app

    with pytest.raises(storage.StorageNotConfiguredError), TestClient(create_app()):
        pass
    warehouse.close()
    get_settings.cache_clear()
    db.get_engine.cache_clear()
