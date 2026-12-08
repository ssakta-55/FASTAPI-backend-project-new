"""A full walk through the API on a REAL PostgreSQL and a REAL Redis.

Normal tests use in-memory SQLite. This one proves the same flow works on the
database and cache used in production. It only runs when RUN_INTEGRATION=1
(the CI 'integration' job sets that, together with DATABASE_URL and REDIS_URL).
"""
import os
import uuid

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_INTEGRATION") != "1",
    reason="needs a real PostgreSQL and Redis (set RUN_INTEGRATION=1)",
)


def test_full_flow_on_postgres_and_redis():
    from fastapi.testclient import TestClient

    from app.cache import RedisBackend, cache
    from app.database import engine
    from app.main import app

    assert engine.dialect.name == "postgresql"
    assert isinstance(cache, RedisBackend)

    run_id = uuid.uuid4().hex[:8]  # so the test can be run again on the same database
    home, away = f"Home-{run_id}", f"Away-{run_id}"

    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}

        body = {"username": f"user-{run_id}", "password": "password123"}
        assert client.post("/register", json=body).status_code == 201
        login = client.post("/login", data=body)
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}

        teams = {"home_team": home, "away_team": away}
        match = client.post("/matches", json=teams, headers=headers)
        assert match.status_code == 201
        match_id = match.json()["id"]
        assert match.json()["created_at"]  # the database filled in the timestamp

        update = client.patch(
            f"/matches/{match_id}/score",
            json={"home_score": 2, "away_score": 1, "status": "finished"},
            headers=headers,
        )
        assert update.status_code == 200

        first = client.get("/leaderboard")
        second = client.get("/leaderboard")
        assert first.headers["X-Cache"] == "MISS"
        assert second.headers["X-Cache"] == "HIT"  # served from the real Redis

        rows = {row["team"]: row for row in first.json()}
        assert rows[home]["points"] == 3
        assert rows[away]["points"] == 0
