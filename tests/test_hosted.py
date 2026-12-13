import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scout.hosted import hosted_app

HOST = "sample.onrender.com"


def test_closed_by_default(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        hosted_app(HOST, "", tmp_path)
    with pytest.raises(ValueError):
        hosted_app("localhost", secrets.token_hex(), tmp_path)


def test_hosted(tmp_path: Path) -> None:
    password = secrets.token_hex()
    with TestClient(hosted_app(HOST, password, tmp_path), base_url=f"https://{HOST}") as c:
        assert c.get("/healthz").text == "ok"
        for path in ("/", "/api/workspace", "/static/app.js", "/api/runs/example/brief.json"):
            assert c.get(path).status_code == 401
        assert c.get("/", headers={"Authorization": "Basic !!!"}).status_code == 401
        assert c.get("/", auth=("scout", "wrong")).status_code == 401
        c.auth = ("scout", password)
        assert c.get("/", headers={"host": "other.test"}).status_code == 400
        assert c.get("/", headers={"x-forwarded-proto": "http"}).status_code == 403
        assert c.get(f"http://{HOST}/", headers={"x-forwarded-proto": "https"}).is_success
        w = c.get("/api/workspace")
        assert "Secure" in w.headers["set-cookie"]
        c.headers.update({"X-Scout": "1"})
        data = {"request": "Data Analyst, Austin, Texas"}
        assert c.post("/api/runs", json=data).status_code == 403
        assert (
            c.post(
                "/api/runs", json=data, headers={"origin": "https://elsewhere.test"}
            ).status_code
            == 403
        )
        c.headers.update({"origin": f"https://{HOST}"})
        t = c.post("/api/runs", json=data).json()
        assert t["status"] == "review_required"
        path = "/api/runs/" + t["thread_id"]
        done = c.post(
            path + "/resume",
            json={"interrupt_id": t["interrupt_id"], "reply": {"action": "approve"}},
        ).json()
        assert done["status"] == "brief_ready"
        assert c.get(path + "/brief.json").json() == done["brief"]
        assert c.get(path + "/brief.md").is_success
