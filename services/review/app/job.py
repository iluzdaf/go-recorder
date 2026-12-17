"""Cloud Run job: runs the reviews the owner approved, one after another, then exits.

go-recorder saves an approved review in the Firestore collection "reviews" (one document per share slug) with the
game's SGF and status "approved", then starts an execution of this job. Each approval is a new run of the review,
kept next to the earlier ones: the review document names it in latest_run, keeps a short summary of every run under
runs.<run>, and the run's parts and what made it go in its own document, reviews/<slug>/runs/<run>. The review
document's own status is the latest run's, which is what the job looks for. The job:

    1. marks runs left "running" by a job that died (older than STALE_AFTER) as "failed"
    2. stops if the owner paused reviews (review_settings/main: paused)
    3. claims the oldest approved review ("running"), runs goreport's steps for both players, and uploads each review
       part to the run as soon as it is written, so the share page fills in step by step
    4. marks it "done" (or "failed" with the error), with its run time, an estimated cost and what made it (the note
       writer and each step's code and settings), and goes back to 2

Parts are stored as JSON text under parts.<B|W>.<part>: Firestore can't hold an array directly inside an array.
A review approved before runs existed has no latest_run: its one run lives on the review document itself.

A run reuses the steps an earlier run of the same game already did. Each review works in its own folder
(<data>/job/<slug>); after a run, that folder (KataGo's analysis, each step's outputs and run manifests, the notes
cache) is saved gzipped in reviews/<slug>/step_cache, and the next run starts from it. goreport's pipeline then only
redoes a step whose code, settings or inputs changed: a new note writer rewrites the notes and the summary, and
KataGo's steps are kept. Losing the cache only makes the next run slower.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import tarfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REVIEWS = "reviews"
RUNS = "runs"
STEP_CACHE = "step_cache"
CHUNK_BYTES = 900_000   # under Firestore's 1 MiB per document
SETTINGS = ("review_settings", "main")
PIPELINE = ("review_settings", "pipeline")   # the job's current version, for /admin's "newer version" marker
STALE_AFTER = timedelta(minutes=45)
UPLOAD_EVERY_SECONDS = 5


def now() -> datetime:
    return datetime.now(timezone.utc)


def cost_per_second() -> float:
    # Cloud Run's L4 job price with 8 vCPU and 32 GiB, as an estimate; billing is per second.
    return float(os.environ.get("REVIEW_COST_PER_HOUR_USD", "1.25")) / 3600


def data_dir() -> Path:
    from goreport.settings import load

    d = Path(load()["paths"]["data_dir"])
    return d if d.is_absolute() else Path(__file__).resolve().parent.parent / d


def changed_parts(review_dir: Path, seen: dict[str, float]) -> dict[str, str]:
    """Part files written since the last look, as Firestore field paths (parts.B.overview) to their JSON text."""
    out: dict[str, str] = {}
    if not review_dir.exists():
        return out
    for path in sorted(review_dir.glob("*/*.json")):
        mtime = path.stat().st_mtime
        if seen.get(str(path)) == mtime:
            continue
        seen[str(path)] = mtime
        color = path.parent.name[-1].upper()   # game ids end in -b / -w
        if color in ("B", "W"):
            out[f"parts.{color}.{path.stem}"] = path.read_text()
    return out


class Uploader(threading.Thread):
    """Copies new review parts to the review document every few seconds while goreport runs."""

    def __init__(self, ref, review_dir: Path):
        super().__init__(daemon=True)
        self.ref, self.review_dir, self.seen = ref, review_dir, {}
        self.stopping = threading.Event()

    def flush(self) -> None:
        fields = changed_parts(self.review_dir, self.seen)
        if fields:
            self.ref.update({**fields, "updated_at": now()})

    def run(self) -> None:
        while not self.stopping.wait(UPLOAD_EVERY_SECONDS):
            try:
                self.flush()
            except Exception as e:   # a failed upload is retried on the next look
                print(f"upload failed, will retry: {e}")

    def stop(self) -> None:
        self.stopping.set()
        self.join()
        self.flush()


class Run:
    """One run of a review: its outcome goes to the run's own document and to its summary on the review document,
    whose status follows the latest run. A review from before runs existed is its own (only) run."""

    SUMMARY = ("status", "decided_at", "started_at", "finished_at", "cost_usd", "writer", "version")

    def __init__(self, ref, run_id: str | None):
        self.ref, self.id = ref, run_id
        self.parts_ref = ref.collection(RUNS).document(run_id) if run_id else ref

    def outcome(self, fields: dict[str, Any]) -> list[tuple[Any, dict[str, Any]]]:
        """The updates that record these fields of the run, as (document, fields) pairs."""
        if not self.id:
            return [(self.ref, fields)]
        summary = {f"runs.{self.id}.{k}": v for k, v in fields.items() if k in self.SUMMARY}
        if "status" in fields:
            summary["status"] = fields["status"]
        return [(self.parts_ref, fields), (self.ref, summary)]

    def update(self, fields: dict[str, Any]) -> None:
        for ref, f in self.outcome(fields):
            ref.update(f)


def run_of(snap) -> Run:
    run_id = snap.get("latest_run")
    return Run(snap.reference, run_id if isinstance(run_id, str) and run_id else None)


def fail_stale(db) -> None:
    for snap in db.collection(REVIEWS).where("status", "==", "running").stream():
        started = snap.get("started_at")
        run = run_of(snap)
        if run.id:
            started = (snap.get("runs") or {}).get(run.id, {}).get("started_at")
        if started is None or now() - started > STALE_AFTER:
            run.update({"status": "failed", "error": "The review stopped before it finished.", "finished_at": now()})


def paused(db) -> bool:
    snap = db.collection(SETTINGS[0]).document(SETTINGS[1]).get()
    return bool(snap.exists and snap.get("paused"))


def claim_next(db):
    """The oldest approved review, now marked running; None when there is none."""
    from google.cloud import firestore

    waiting = sorted(db.collection(REVIEWS).where("status", "==", "approved").stream(),
                     key=lambda s: s.get("decided_at"))
    for snap in waiting:
        @firestore.transactional
        def take(tx, ref=snap.reference) -> bool:
            current = ref.get(transaction=tx)
            if not current.exists or current.get("status") != "approved":
                return False
            for doc, fields in run_of(current).outcome({"status": "running", "started_at": now(), "error": None}):
                tx.update(doc, fields)
            return True

        if take(db.transaction()):
            return snap.reference
    return None


def made_by(data: Path, game_ids: list[str]) -> dict[str, Any]:
    """What made a run: the note writer, and each step's code hash and settings (from goreport's run manifests)."""
    from goreport.llm import author
    from goreport.settings import load

    steps: dict[str, Any] = {}
    for gid in [*game_ids, "_all"]:
        for path in sorted((data / "runs" / gid).glob("*.json")):
            try:
                manifest = json.loads(path.read_text())
            except (OSError, ValueError):
                continue
            if manifest.get("produced_by"):
                steps.setdefault(manifest.get("step", path.stem), manifest["produced_by"])
    return {"writer": author(load()), "steps": steps}


def pack_steps(work: Path) -> bytes:
    """A review's folder as gzipped tar, without the uploaded SGF (the next run writes its own)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path in sorted(work.iterdir()):
            if path.name != "uploads":
                tar.add(path, arcname=path.name)
    return buf.getvalue()


def unpack_steps(blob: bytes, work: Path) -> None:
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        tar.extractall(work, filter="data")


def save_steps(ref, work: Path) -> int:
    """Saves the review's folder for its next run, in chunks; the index document goes last, so a save that stops
    halfway leaves the previous index pointing at chunks that no longer fit together, which restore then ignores."""
    blob = pack_steps(work)
    cache = ref.collection(STEP_CACHE)
    chunks = [blob[i:i + CHUNK_BYTES] for i in range(0, len(blob), CHUNK_BYTES)] or [b""]
    for i, chunk in enumerate(chunks):
        cache.document(str(i)).set({"data": chunk})
    cache.document("index").set({"chunks": len(chunks), "bytes": len(blob), "saved_at": now()})
    return len(blob)


def restore_steps(ref, work: Path) -> bool:
    """Puts back what the review's last run saved; False when there is nothing (or nothing usable) to start from."""
    cache = ref.collection(STEP_CACHE)
    index = cache.document("index").get()
    if not index.exists:
        return False
    blob = b"".join(cache.document(str(i)).get().get("data") for i in range(int(index.get("chunks"))))
    unpack_steps(blob, work)
    return True


def pipeline_version(cfg) -> dict[str, Any]:
    """What this job would make a review with: the note writer and each step's code hash and settings, and one short
    hash of them all. A run records the hash; /admin marks a review whose latest run has another one."""
    from goreport.llm import author
    from goreport.pipeline import Ctx, goreport_steps, produced_by
    from goreport.settings import ROOT

    ctx = Ctx(cfg, ROOT, [], write_notes=True)
    steps = {step.name: produced_by(ctx, step) for step in goreport_steps()}
    writer = author(cfg)
    digest = hashlib.sha256(json.dumps({"writer": writer, "steps": steps}, sort_keys=True, default=str).encode())
    return {"version": digest.hexdigest()[:12], "writer": writer, "steps": steps}


def record_pipeline(db, current: dict[str, Any]) -> None:
    db.collection(PIPELINE[0]).document(PIPELINE[1]).set({**current, "updated_at": now()})


def run_one(ref) -> None:
    from goreport.cli import cmd_review
    from goreport.settings import load

    snap = ref.get()
    doc: dict[str, Any] = snap.to_dict()
    run = run_of(snap)
    if not doc.get("sgf"):
        run.update({"status": "failed", "error": "No game record was saved with the approval.", "finished_at": now()})
        return
    started = time.monotonic()
    data = data_dir() / "job" / ref.id   # this review's own folder: only its parts get uploaded
    shutil.rmtree(data, ignore_errors=True)
    data.mkdir(parents=True)
    try:
        if restore_steps(ref, data):
            print(f"review {ref.id}: starting from the steps its last run saved")
    except Exception as e:   # a cache that can't be read only means redoing the steps
        print(f"could not restore the last run's steps, starting fresh: {e}")
        shutil.rmtree(data, ignore_errors=True)
        data.mkdir(parents=True)
    review_dir = data / "review"
    sgf = data / "uploads" / f"{ref.id}.sgf"
    sgf.parent.mkdir(parents=True, exist_ok=True)
    sgf.write_text(doc["sgf"])
    cfg = load()
    try:
        version = pipeline_version(cfg)["version"]
    except Exception as e:   # a missing version only means /admin can't tell whether it is current
        print(f"could not work out the pipeline version: {e}")
        version = None
    cfg["paths"]["data_dir"] = str(data)

    uploader = Uploader(run.parts_ref, review_dir)
    uploader.start()
    ids: list[str] = []
    try:
        ids = cmd_review(cfg, str(sgf), None, True) or []
        status, error = ("done", None) if ids else ("failed", "The game is too short to review.")
    except Exception as e:
        status, error = "failed", f"{type(e).__name__}: {e}"
    finally:
        uploader.stop()
    if ids:
        try:
            print(f"review {ref.id}: saved {save_steps(ref, data) / 1e6:.1f} MB of steps for the next run")
        except Exception as e:   # the review is done; the next run just redoes the steps
            print(f"could not save the steps for the next run: {e}")
    seconds = time.monotonic() - started
    try:
        stamp = made_by(data, ids)
    except Exception as e:   # a missing stamp mustn't lose the review
        print(f"could not record what made the review: {e}")
        stamp = {}
    run.update({"status": status, "error": error, "finished_at": now(), "run_seconds": round(seconds),
                "cost_usd": round(seconds * cost_per_second(), 4), "made_by": stamp,
                "writer": stamp.get("writer"), "version": version})
    print(f"review {ref.id}: {status} in {seconds:.0f}s" + (f" ({error})" if error else ""))


def main() -> None:
    from google.cloud import firestore

    db = firestore.Client(project=os.environ.get("GCP_PROJECT_ID") or None,
                          database=os.environ.get("FIRESTORE_DATABASE_ID", "(default)"))
    fail_stale(db)
    try:
        from goreport.settings import load
        record_pipeline(db, pipeline_version(load()))
    except Exception as e:
        print(f"could not record the pipeline version: {e}")
    while not paused(db):
        ref = claim_next(db)
        if ref is None:
            break
        run_one(ref)
    print("no approved reviews left")


if __name__ == "__main__":
    main()
