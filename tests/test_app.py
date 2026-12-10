from fastapi.testclient import TestClient
from app.main import app, Base, engine

client = TestClient(app)


def setup_function():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def test_health_check():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_shorten_redirect_and_stats():
    create_res = client.post("/api/shorten", json={"url": "https://example.com/docs/getting-started"})
    assert create_res.status_code == 201
    data = create_res.json()
    code = data["short_code"]
    assert data["original_url"] == "https://example.com/docs/getting-started"
    assert data["clicks"] == 0

    redirect_res = client.get(f"/{code}", follow_redirects=False)
    assert redirect_res.status_code == 307
    assert redirect_res.headers["location"] == "https://example.com/docs/getting-started"

    stats_res = client.get(f"/api/stats/{code}")
    assert stats_res.status_code == 200
    assert stats_res.json()["clicks"] == 1


def test_custom_code_and_delete():
    create_res = client.post(
        "/api/shorten",
        json={"url": "https://github.com", "custom_code": "gh-link"},
    )
    assert create_res.status_code == 201
    assert create_res.json()["short_code"] == "gh-link"

    dup_res = client.post(
        "/api/shorten",
        json={"url": "https://fastapi.tiangolo.com", "custom_code": "gh-link"},
    )
    assert dup_res.status_code == 409

    del_res = client.delete("/api/urls/gh-link")
    assert del_res.status_code == 204

    missing_res = client.get("/api/stats/gh-link")
    assert missing_res.status_code == 404
