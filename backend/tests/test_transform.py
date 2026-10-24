def test_transform_builds_models(client):
    pid = client.post(
        "/api/pipelines", json={"name": "demo", "source": "example", "params": {"rows": 48}}
    ).json()["id"]
    client.post(f"/api/pipelines/{pid}/run")

    r = client.post("/api/transform/run").json()
    assert r["success"], r
    tables = {(t["schema_name"], t["table_name"]) for t in client.get("/api/data/tables").json()}
    assert ("marts", "daily_revenue") in tables
