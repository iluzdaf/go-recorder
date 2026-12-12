import json

import pytest
from fastapi.testclient import TestClient

import app.main as main
from goreport import cli

SGF = "(;GM[1]FF[4]SZ[9]PB[Ann]PW[Bob];B[ee];W[cc])"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GOREPORT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("REVIEW_API_KEY", raising=False)
    return TestClient(main.app)


def test_health_says_what_is_missing(client, monkeypatch):
    monkeypatch.setattr(main, "missing_files", lambda cfg: ["/opt/katago/kata1.bin.gz"])
    r = client.get("/health")
    assert r.status_code == 503 and r.json()["detail"]["missing"] == ["/opt/katago/kata1.bin.gz"]
    monkeypatch.setattr(main, "missing_files", lambda cfg: [])
    assert client.get("/health").json() == {"status": "ok"}


def test_review_needs_the_key_when_one_is_set(client, monkeypatch):
    monkeypatch.setenv("REVIEW_API_KEY", "secret")
    assert client.post("/review", json={"sgf": SGF}).status_code == 401
    assert client.post("/review", json={"sgf": SGF}, headers={"X-API-Key": "wrong"}).status_code == 401


def test_review_returns_each_sides_parts(client, monkeypatch, tmp_path):
    seen = {}

    def fake_review(cfg, path, side, notes):
        seen.update(sgf=open(path).read(), side=side, notes=notes)
        for gid in ("g-b", "g-w"):
            d = tmp_path / "review" / gid
            d.mkdir(parents=True)
            (d / "overview.json").write_text(json.dumps({"part": "overview", "game_id": gid}))
        return ["g-b", "g-w"]

    monkeypatch.setattr(cli, "cmd_review", fake_review)
    r = client.post("/review", json={"sgf": SGF, "notes": False})
    assert r.status_code == 200
    body = r.json()
    assert [(s["game_id"], s["color"]) for s in body["sides"]] == [("g-b", "B"), ("g-w", "W")]
    assert body["sides"][0]["parts"]["overview"]["game_id"] == "g-b"
    assert seen == {"sgf": SGF, "side": None, "notes": False}


def test_review_refuses_what_is_not_a_reviewable_game(client, monkeypatch):
    assert client.post("/review", json={"sgf": "hello"}).status_code == 400
    assert client.post("/review", json={"sgf": "(" + "x" * main.MAX_SGF_BYTES}).status_code == 413
    assert client.post("/review", json={"sgf": SGF, "side": "X"}).status_code == 422
    monkeypatch.setattr(cli, "cmd_review", lambda *a: [])
    r = client.post("/review", json={"sgf": SGF})
    assert r.status_code == 422 and "too short" in r.json()["detail"]
