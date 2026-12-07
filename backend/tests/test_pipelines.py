from fastapi.testclient import TestClient


def test_crud(client: TestClient) -> None:
    assert client.get("/api/pipelines/sources").json() == [
        "byma_candles",
        "example",
        "indicators",
        "yahoo_market",
    ]

    r = client.post("/api/pipelines", json={"name": "demo", "source": "example"})
    assert r.status_code == 201
    pipeline_id = r.json()["id"]

    duplicate = client.post("/api/pipelines", json={"name": "demo", "source": "example"})
    assert duplicate.status_code == 409
    invalid = client.post("/api/pipelines", json={"name": "x", "source": "nope"})
    assert invalid.status_code == 422

    r = client.patch(f"/api/pipelines/{pipeline_id}", json={"params": {"rows": 5}})
    assert r.json()["params"] == {"rows": 5}

    assert len(client.get("/api/pipelines").json()) == 1
    assert client.delete(f"/api/pipelines/{pipeline_id}").status_code == 204
    assert client.get(f"/api/pipelines/{pipeline_id}").status_code == 404


def test_disabled_pipeline_cannot_run(client: TestClient) -> None:
    pipeline_id = client.post(
        "/api/pipelines", json={"name": "off", "source": "example", "enabled": False}
    ).json()["id"]
    assert client.post(f"/api/pipelines/{pipeline_id}/run").status_code == 409
