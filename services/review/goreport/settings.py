"""Settings, from the environment: the container sets them, locally `uv run --env-file .env ...` does.

    GOREPORT_DATA_DIR      where step outputs go (relative to services/review)   data
    KATAGO_BINARY          the KataGo executable                                  katago
    KATAGO_CONFIG          analysis engine config                                 analysis.cfg next to the binary's share dir
    KATAGO_MODEL           main network (.bin.gz)                                 models/kata1.bin.gz
    KATAGO_HUMAN_MODEL     Human SL network; empty turns it off                   models/b18c384nbt-humanv0.bin.gz
    KATAGO_VISITS          visits per position in the first pass                  100
    KATAGO_RULES           rules when the SGF names none                          japanese
    GOREPORT_DEFAULT_RANK  rank assumed when the SGF has none and no estimate     20k
    GOREPORT_LLM_MODEL, OLLAMA_HOST, GOREPORT_LLM_TIMEOUT   the note writer (llm.py)

The result keeps the shape the steps read: cfg["paths"], cfg["katago"], cfg["player"], cfg["llm"].
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

DEFAULTS = {
    "GOREPORT_DATA_DIR": "data",
    "KATAGO_BINARY": "katago",
    "KATAGO_CONFIG": "katago/analysis.cfg",
    "KATAGO_MODEL": "models/kata1.bin.gz",
    "KATAGO_HUMAN_MODEL": "models/b18c384nbt-humanv0.bin.gz",
    "KATAGO_VISITS": "100",
    "KATAGO_RULES": "japanese",
    "GOREPORT_DEFAULT_RANK": "20k",
}


ROOT = Path(__file__).resolve().parent.parent   # services/review: relative paths start here


def _path(v: str) -> str:
    return str(Path(v).expanduser() if Path(v).expanduser().is_absolute() else ROOT / v)


def load(env: dict[str, str] | None = None) -> dict[str, Any]:
    """Relative paths are taken from services/review; KATAGO_BINARY may also be a name on PATH."""
    e = {**DEFAULTS, **{k: v for k, v in (os.environ if env is None else env).items() if k in DEFAULTS and v != ""}}
    human = (os.environ if env is None else env).get("KATAGO_HUMAN_MODEL", DEFAULTS["KATAGO_HUMAN_MODEL"])
    return {
        "paths": {"data_dir": e["GOREPORT_DATA_DIR"]},
        "katago": {
            "binary": e["KATAGO_BINARY"],
            "config": _path(e["KATAGO_CONFIG"]),
            "model": _path(e["KATAGO_MODEL"]),
            "human_model": _path(human) if human else None,
            "visits": int(e["KATAGO_VISITS"]),
            "rules": e["KATAGO_RULES"],
        },
        "player": {"default_rank": e["GOREPORT_DEFAULT_RANK"]},
        "llm": {},   # llm.settings reads its own variables
    }


def missing_files(cfg: dict[str, Any]) -> list[str]:
    """The KataGo files that aren't there, for /health and a clear error before a run."""
    import shutil
    k = cfg["katago"]
    need = [k["config"], k["model"]] + ([k["human_model"]] if k["human_model"] else [])
    out = [p for p in need if not Path(p).exists()]
    if not (Path(k["binary"]).exists() or shutil.which(k["binary"])):
        out.insert(0, k["binary"])
    return out
