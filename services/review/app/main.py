"""FastAPI entrypoint for the game review service.

    GET  /health   200 {"status": "ok"} when KataGo's files are there, else 503 with what is missing
    POST /review   {"sgf": "<SGF text>", "side": "B" | "W" | null, "notes": true}
                   runs goreport's steps for both players (or one side) and returns each side's review parts

One review runs at a time (Cloud Run is set to one request per instance): KataGo and Ollama use the whole card.
A review takes minutes; the caller waits. Writing parts to Firestore as each step finishes comes with the queue.
"""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from goreport.review_parts import PARTS, part_path
from goreport.settings import load, missing_files

from .auth import require_api_key

app = FastAPI(title="Go Game Review", version="0.1.0")
_one_at_a_time = threading.Lock()
MAX_SGF_BYTES = 200_000


class ReviewRequest(BaseModel):
    sgf: str = Field(min_length=1)
    side: Literal["B", "W"] | None = None
    notes: bool = True   # false: engine work only, no written notes or summary


class SideReview(BaseModel):
    game_id: str
    color: Literal["B", "W"]
    parts: dict[str, dict]


class ReviewResult(BaseModel):
    sides: list[SideReview]


@app.get("/health")
def health():
    missing = missing_files(load())
    if missing:
        raise HTTPException(status_code=503, detail={"status": "not ready", "missing": missing})
    return {"status": "ok"}


def _run(req: ReviewRequest) -> ReviewResult:
    from goreport.cli import cmd_review

    cfg = load()
    data = Path(cfg["paths"]["data_dir"])
    data = data if data.is_absolute() else Path(__file__).resolve().parent.parent / data
    raw = req.sgf.encode()
    path = data / "uploads" / f"{hashlib.sha256(raw).hexdigest()[:16]}.sgf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    with _one_at_a_time:
        ids = cmd_review(cfg, str(path), req.side, req.notes)
    if not ids:
        raise HTTPException(status_code=422, detail="Game too short to review")
    sides = []
    for gid in ids:
        parts = {}
        for name in PARTS:
            p = part_path(data, gid, name)
            if p.exists():
                parts[name] = json.loads(p.read_text())
        sides.append(SideReview(game_id=gid, color=gid[-1].upper(), parts=parts))
    return ReviewResult(sides=sides)


@app.post("/review", response_model=ReviewResult)
async def review(req: ReviewRequest, _: None = Depends(require_api_key)) -> ReviewResult:
    if len(req.sgf.encode()) > MAX_SGF_BYTES:
        raise HTTPException(status_code=413, detail="SGF too large")
    if not req.sgf.lstrip().startswith("("):
        raise HTTPException(status_code=400, detail="Not an SGF")
    try:
        return await run_in_threadpool(_run, req)
    except HTTPException:
        raise
    except ValueError as e:   # sgfmill's parse errors
        raise HTTPException(status_code=400, detail=f"Couldn't read the SGF: {e}") from e
