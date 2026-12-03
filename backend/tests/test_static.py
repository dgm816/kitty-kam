from tests.test_health import make_client


def test_serves_built_frontend_without_shadowing_api(tmp_path):
    (tmp_path / "index.html").write_text("<h1>kitty</h1>")
    client = make_client(static_dir=str(tmp_path))
    assert "kitty" in client.get("/").text
    assert client.get("/api/health").json()["status"] == "ok"


def test_runs_without_a_frontend_build():
    assert make_client().get("/api/health").status_code == 200
