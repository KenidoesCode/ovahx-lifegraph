from fastapi.testclient import TestClient

from app.main import create_app

FOREIGN = {"origin": "https://elsewhere.example"}


def test_default_mode_is_local_only(monkeypatch):
    monkeypatch.delenv("LIFEGRAPH_PUBLIC_DEMO", raising=False)
    client = TestClient(create_app())
    assert client.get("/api/health", headers=FOREIGN).status_code == 403
    assert client.get("/api/health", headers={"host": "demo.example"}).status_code == 400


def test_public_demo_allows_same_origin_only(monkeypatch, tmp_path):
    (tmp_path / "index.html").write_text("<p>app</p>")
    monkeypatch.setenv("LIFEGRAPH_PUBLIC_DEMO", "1")
    monkeypatch.setenv("LIFEGRAPH_STATIC_DIR", str(tmp_path))
    client = TestClient(create_app())
    own = {"host": "demo.example", "origin": "https://demo.example"}
    assert client.get("/api/health", headers=own).status_code == 200
    assert client.get("/api/health", headers={**own, **FOREIGN}).status_code == 403
    assert client.get("/ask").text == "<p>app</p>"
    assert client.get("/api/unknown").status_code == 404
    assert client.get("/%2e%2e/%2e%2e/etc/passwd").text == "<p>app</p>"
