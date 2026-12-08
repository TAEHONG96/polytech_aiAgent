"""Create a disposable trainee session fixture for the read-only browser smoke."""
import os
from uuid import uuid4

from fastapi.testclient import TestClient

from app.settings import settings
from main import app


def main():
    if os.environ.get("RUN_POSTGRES_TESTS") != "1" or os.environ.get("AGENT_PROVIDER") != "fake":
        raise SystemExit("Run this fixture in the disposable Fake QA test container.")
    origin = settings().origin
    credentials = {"username": "synthetic-ops-smoke", "password": "synthetic-ops-smoke-password"}
    with TestClient(app, base_url=origin, headers={"Origin": origin}) as client:
        client.post("/api/v1/auth/register", json=credentials).raise_for_status()
        login = client.post("/api/v1/auth/login", json=credentials)
        login.raise_for_status()
        run = client.post("/api/v1/simulation-runs", headers={
            "Idempotency-Key": str(uuid4()), "X-CSRF-Token": login.json()["csrf_token"],
        }, json={"scenario_key": "dco-basic", "scenario_version": "1.1"})
        run.raise_for_status()
        print(run.json()["id"])


if __name__ == "__main__":
    main()
