"""The Cloud Run job's own logic, with Firestore and goreport replaced by small fakes."""

from __future__ import annotations

import json
import os
import shutil
from datetime import timedelta

import pytest

from app import job


class FakeSnap:
    def __init__(self, ref):
        self.reference, self.id = ref, ref.id
        self.exists = ref.id in ref.store

    def get(self, field, **_):
        return self.reference.store[self.id].get(field) if self.exists else None

    def to_dict(self):
        return dict(self.reference.store[self.id])


class FakeRef:
    def __init__(self, store, doc_id):
        self.store, self.id = store, doc_id
        self.updates: list[dict] = []

    def get(self, transaction=None):
        return FakeSnap(self)

    def collection(self, name):
        store, parent = self.store, self.id
        return type("FakeCollection", (), {"document": lambda _, doc_id: FakeRef(store, f"{parent}/{name}/{doc_id}")})()

    def set(self, fields):
        self.store[self.id] = dict(fields)

    def update(self, fields):
        self.updates.append(fields)
        doc = self.store[self.id]
        for path, value in fields.items():
            *parents, last = path.split(".")
            target = doc
            for p in parents:
                target = target.setdefault(p, {})
            target[last] = value


def test_changed_parts_reports_each_written_part_once(tmp_path):
    (tmp_path / "abc-b").mkdir()
    (tmp_path / "abc-w").mkdir()
    (tmp_path / "abc-b" / "overview.json").write_text('{"part": "overview"}')
    (tmp_path / "abc-w" / "moments.json").write_text('{"part": "moments"}')
    seen: dict[str, float] = {}

    first = job.changed_parts(tmp_path, seen)
    assert first == {"parts.B.overview": '{"part": "overview"}', "parts.W.moments": '{"part": "moments"}'}
    assert job.changed_parts(tmp_path, seen) == {}

    path = tmp_path / "abc-b" / "overview.json"
    path.write_text('{"part": "overview", "v": 2}')
    os.utime(path, (path.stat().st_atime, path.stat().st_mtime + 5))
    assert job.changed_parts(tmp_path, seen) == {"parts.B.overview": '{"part": "overview", "v": 2}'}


def test_changed_parts_with_no_review_yet(tmp_path):
    assert job.changed_parts(tmp_path / "missing", {}) == {}


def _review_store(tmp_path, monkeypatch):
    monkeypatch.setenv("GOREPORT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(job, "UPLOAD_EVERY_SECONDS", 0.01)
    store = {"a1b2c3d4": {"status": "running", "sgf": "(;GM[1]SZ[19];B[pd])"}}
    return store, FakeRef(store, "a1b2c3d4")


def test_run_one_uploads_parts_and_marks_done(tmp_path, monkeypatch):
    store, ref = _review_store(tmp_path, monkeypatch)

    def fake_review(cfg, sgf_path, side, notes):
        assert open(sgf_path).read() == "(;GM[1]SZ[19];B[pd])"
        assert notes is True and side is None
        for gid in ("g-b", "g-w"):
            d = tmp_path / "job" / "a1b2c3d4" / "review" / gid
            d.mkdir(parents=True)
            (d / "overview.json").write_text(json.dumps({"part": "overview", "game_id": gid}))
        return ["g-b", "g-w"]

    monkeypatch.setattr("goreport.cli.cmd_review", fake_review)
    job.run_one(ref)

    doc = store["a1b2c3d4"]
    assert doc["status"] == "done" and doc["error"] is None
    assert json.loads(doc["parts"]["B"]["overview"])["game_id"] == "g-b"
    assert json.loads(doc["parts"]["W"]["overview"])["game_id"] == "g-w"
    assert doc["cost_usd"] >= 0 and "run_seconds" in doc


def test_run_one_marks_a_short_game_failed(tmp_path, monkeypatch):
    store, ref = _review_store(tmp_path, monkeypatch)
    monkeypatch.setattr("goreport.cli.cmd_review", lambda *a: [])

    job.run_one(ref)

    assert store["a1b2c3d4"]["status"] == "failed"
    assert "too short" in store["a1b2c3d4"]["error"]


def test_run_one_keeps_the_error_when_goreport_fails(tmp_path, monkeypatch):
    store, ref = _review_store(tmp_path, monkeypatch)

    def boom(*a):
        raise RuntimeError("KataGo exited")

    monkeypatch.setattr("goreport.cli.cmd_review", boom)
    job.run_one(ref)

    assert store["a1b2c3d4"]["status"] == "failed"
    assert store["a1b2c3d4"]["error"] == "RuntimeError: KataGo exited"


@pytest.mark.parametrize("hours,expected", [("1.25", 1.25 / 3600), ("3.6", 0.001)])
def test_cost_per_second(monkeypatch, hours, expected):
    monkeypatch.setenv("REVIEW_COST_PER_HOUR_USD", hours)
    assert job.cost_per_second() == pytest.approx(expected)


def test_stale_after_is_longer_than_a_review():
    assert job.STALE_AFTER > timedelta(minutes=30)


def test_run_one_fails_an_approval_without_a_game_record(tmp_path, monkeypatch):
    store, ref = _review_store(tmp_path, monkeypatch)
    del store["a1b2c3d4"]["sgf"]
    monkeypatch.setattr("goreport.cli.cmd_review", lambda *a: pytest.fail("should not run"))

    job.run_one(ref)

    assert store["a1b2c3d4"]["status"] == "failed"


def _run_store(tmp_path, monkeypatch):
    monkeypatch.setenv("GOREPORT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GOREPORT_LLM_MODEL", "qwen3:8b")
    monkeypatch.setattr(job, "UPLOAD_EVERY_SECONDS", 0.01)
    store = {
        "a1b2c3d4": {"status": "running", "sgf": "(;GM[1]SZ[19];B[pd])", "latest_run": "r2",
                     "runs": {"r1": {"status": "done", "cost_usd": 0.2}, "r2": {"status": "running"}}},
        "a1b2c3d4/runs/r2": {"status": "running", "parts": {}},
    }
    return store, FakeRef(store, "a1b2c3d4")


def test_run_one_writes_a_new_run_and_keeps_the_earlier_one(tmp_path, monkeypatch):
    store, ref = _run_store(tmp_path, monkeypatch)

    def fake_review(cfg, sgf_path, side, notes):
        d = tmp_path / "job" / "a1b2c3d4" / "review" / "g-b"
        d.mkdir(parents=True)
        (d / "overview.json").write_text(json.dumps({"part": "overview"}))
        manifests = tmp_path / "job" / "a1b2c3d4" / "runs" / "g-b"
        manifests.mkdir(parents=True)
        (manifests / "notes.json").write_text(json.dumps(
            {"step": "notes", "produced_by": {"step": "notes", "code": "abc", "settings": {"llm": "qwen3:8b"}}}))
        return ["g-b", "g-w"]

    monkeypatch.setattr("goreport.cli.cmd_review", fake_review)
    job.run_one(ref)

    run = store["a1b2c3d4/runs/r2"]
    assert run["status"] == "done" and json.loads(run["parts"]["B"]["overview"]) == {"part": "overview"}
    assert run["made_by"]["writer"] == "qwen3:8b via Ollama"
    assert run["made_by"]["steps"]["notes"]["code"] == "abc"
    review = store["a1b2c3d4"]
    assert review["status"] == "done" and "parts" not in review
    assert review["runs"]["r2"]["status"] == "done" and review["runs"]["r2"]["writer"] == "qwen3:8b via Ollama"
    assert review["runs"]["r2"]["cost_usd"] >= 0 and "made_by" not in review["runs"]["r2"]
    assert review["runs"]["r1"] == {"status": "done", "cost_usd": 0.2}


def test_a_run_records_its_summary_on_the_review_and_the_rest_on_its_own_document():
    store = {"s": {}, "s/runs/r": {}}
    run = job.Run(FakeRef(store, "s"), "r")
    updates = run.outcome({"status": "failed", "error": "x", "run_seconds": 3})
    assert [(ref.id, fields) for ref, fields in updates] == [
        ("s/runs/r", {"status": "failed", "error": "x", "run_seconds": 3}),
        ("s", {"runs.r.status": "failed", "status": "failed"}),
    ]
    # a review from before runs existed keeps everything on its own document
    legacy = job.Run(FakeRef(store, "s"), None)
    assert [(ref.id, f) for ref, f in legacy.outcome({"status": "done"})] == [("s", {"status": "done"})]


def test_a_rerun_starts_from_the_steps_the_last_run_saved(tmp_path, monkeypatch):
    store, ref = _run_store(tmp_path, monkeypatch)
    seen_at_start: list[list[str]] = []

    def fake_review(cfg, sgf_path, side, notes):
        work = tmp_path / "job" / "a1b2c3d4"
        assert cfg["paths"]["data_dir"] == str(work)
        seen_at_start.append(sorted(p.relative_to(work).as_posix() for p in work.rglob("*.json")))
        (work / "analysis").mkdir(exist_ok=True)
        (work / "analysis" / "g-b.json").write_text('{"positions": []}')
        (work / "review" / "g-b").mkdir(parents=True, exist_ok=True)
        (work / "review" / "g-b" / "overview.json").write_text('{"part": "overview"}')
        return ["g-b", "g-w"]

    monkeypatch.setattr("goreport.cli.cmd_review", fake_review)
    monkeypatch.setattr(job, "CHUNK_BYTES", 100)   # several chunks
    job.run_one(ref)
    assert store["a1b2c3d4/step_cache/index"]["chunks"] > 1

    # the job's disk is gone before the next run
    shutil.rmtree(tmp_path / "job")
    store["a1b2c3d4"]["latest_run"] = "r3"
    store["a1b2c3d4/runs/r3"] = {"status": "running", "parts": {}}
    job.run_one(ref)

    assert seen_at_start == [[], ["analysis/g-b.json", "review/g-b/overview.json"]]
    # its parts are uploaded to the new run even when no step rewrites them
    assert json.loads(store["a1b2c3d4/runs/r3"]["parts"]["B"]["overview"]) == {"part": "overview"}


def test_a_broken_step_cache_means_starting_fresh(tmp_path, monkeypatch):
    store, ref = _run_store(tmp_path, monkeypatch)
    store["a1b2c3d4/step_cache/index"] = {"chunks": 1}
    store["a1b2c3d4/step_cache/0"] = {"data": b"not a tar"}
    monkeypatch.setattr("goreport.cli.cmd_review", lambda *a: ["g-b"])

    job.run_one(ref)

    assert store["a1b2c3d4"]["status"] == "done"


def test_a_rerun_keeps_the_rank_estimated_before(tmp_path):
    from goreport import cli

    cfg = {"paths": {"data_dir": str(tmp_path)}}
    moves = [{"gtp": "D4"}]
    estimated = {"color": "B", "rank": "14k", "rank_source": "estimated", "rank_label": "about 14k", "name": None}
    cli.write_json(tmp_path / "games" / "g-b.json", {"game_id": "g-b", "moves": moves, "me": estimated})

    again = {"game_id": "g-b", "moves": moves, "me": {"color": "B", "rank": None, "name": None}}
    cli.reuse_estimate(cfg, again)
    assert again["me"] == estimated

    other = {"game_id": "g-b", "moves": [{"gtp": "Q16"}], "me": {"color": "B", "rank": None, "name": None}}
    cli.reuse_estimate(cfg, other)
    assert other["me"]["rank"] is None


def test_the_pipeline_version_changes_with_the_writer_and_is_recorded_on_the_run(tmp_path, monkeypatch):
    from goreport.settings import load

    cfg = load()
    first = job.pipeline_version(cfg)
    assert len(first["version"]) == 12 and "notes" in first["steps"]
    assert job.pipeline_version(load())["version"] == first["version"]
    cfg["llm"]["model"] = "some-other-model"
    assert job.pipeline_version(cfg)["version"] != first["version"]

    store, ref = _run_store(tmp_path, monkeypatch)
    monkeypatch.setattr("goreport.cli.cmd_review", lambda *a: ["g-b"])
    job.run_one(ref)
    assert store["a1b2c3d4/runs/r2"]["version"] == first["version"]
    assert store["a1b2c3d4"]["runs"]["r2"]["version"] == first["version"]
