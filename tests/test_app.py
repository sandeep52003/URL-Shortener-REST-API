from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.main import Base, app, get_db


@pytest.fixture()
def client():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()


def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_shorten_redirect_and_stats(client):
    created = client.post(
        "/api/shorten",
        json={"url": "https://example.com/docs/getting-started"},
    )
    assert created.status_code == 201
    data = created.json()
    code = data["short_code"]
    assert data["original_url"] == "https://example.com/docs/getting-started"
    assert data["clicks"] == 0
    assert data["short_url"].endswith(f"/{code}")

    redirected = client.get(f"/{code}", follow_redirects=False)
    assert redirected.status_code == 307
    assert redirected.headers["location"] == "https://example.com/docs/getting-started"

    stats = client.get(f"/api/stats/{code}")
    assert stats.status_code == 200
    assert stats.json()["clicks"] == 1


def test_custom_code_duplicate_and_delete(client):
    first = client.post(
        "/api/shorten",
        json={"url": "https://github.com", "custom_code": " gh-link "},
    )
    assert first.status_code == 201
    assert first.json()["short_code"] == "gh-link"

    duplicate = client.post(
        "/api/shorten",
        json={"url": "https://fastapi.tiangolo.com", "custom_code": "gh-link"},
    )
    assert duplicate.status_code == 409

    deleted = client.delete("/api/urls/gh-link")
    assert deleted.status_code == 204
    assert client.get("/api/stats/gh-link").status_code == 404


@pytest.mark.parametrize("url", ["ftp://example.com/file.zip", "javascript:alert(1)", "not-a-url"])
def test_rejects_non_http_or_invalid_urls(client, url):
    response = client.post("/api/shorten", json={"url": url})
    assert response.status_code == 422


@pytest.mark.parametrize("code", ["ab", "a" * 33, "bad code", "bad/code", "ümlaut"])
def test_rejects_invalid_custom_codes(client, code):
    response = client.post(
        "/api/shorten",
        json={"url": "https://example.com", "custom_code": code},
    )
    assert response.status_code == 422


def test_rejects_expired_timestamp(client):
    response = client.post(
        "/api/shorten",
        json={
            "url": "https://example.com",
            "expires_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
        },
    )
    assert response.status_code == 422


def test_accepts_future_timezone_aware_expiry(client):
    expiry = datetime.now(timezone.utc) + timedelta(days=1)
    response = client.post(
        "/api/shorten",
        json={"url": "https://example.com", "expires_at": expiry.isoformat()},
    )
    assert response.status_code == 201
    assert response.json()["expires_at"] is not None


def test_naive_expiry_is_interpreted_as_utc(client):
    future = (datetime.now(timezone.utc) + timedelta(days=1)).replace(tzinfo=None)
    response = client.post(
        "/api/shorten",
        json={"url": "https://example.com", "expires_at": future.isoformat()},
    )
    assert response.status_code == 201


def test_expired_short_url_returns_gone_and_stats_flag(client):
    from app.main import URLRecord

    # Insert through the test database override to avoid relying on a developer's local DB.
    db_gen = app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        db.add(
            URLRecord(
                short_code="expired-link",
                original_url="https://example.com",
                expires_at=datetime(2000, 1, 1),
            )
        )
        db.commit()
    finally:
        db_gen.close()

    response = client.get("/expired-link", follow_redirects=False)
    assert response.status_code == 410
    stats = client.get("/api/stats/expired-link")
    assert stats.status_code == 200
    assert stats.json()["is_expired"] is True


def test_unknown_short_code_returns_404(client):
    assert client.get("/does-not-exist").status_code == 404
    assert client.get("/api/stats/does-not-exist").status_code == 404
    assert client.delete("/api/urls/does-not-exist").status_code == 404
