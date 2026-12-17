"""The LLM harness: every written part of a review (notes, summary, themes) asks for text through here.

One backend for now, Ollama, running an open model on the same machine (the worker's own graphics card in the cloud).
Each request asks for a JSON object that matches a schema (Ollama's structured outputs), and returns it as a dict.

Settings, from the environment (see settings.py for the rest):

    GOREPORT_LLM_MODEL   model name as Ollama knows it                  default: DEFAULT_MODEL
    OLLAMA_HOST          where Ollama listens                           default: http://localhost:11434
    GOREPORT_LLM_TIMEOUT seconds to wait for one answer                 default: 600

The written text is checked by the callers (coach_writer.validate, game_summary.validate, themes), and a failed check is
sent back as feedback for another try, whichever model wrote it.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Callable

DEFAULT_MODEL = "qwen3:8b"   # with the code owning the facts, as good as qwen3:14b at picking them, in about 60% of the time (Dec 2026)
DEFAULT_HOST = "http://localhost:11434"
TEMPERATURE = 0.3
NUM_CTX = 16384   # rules, examples and a game's facts run to several thousand tokens; Ollama's default window cuts them

Runner = Callable[[str], dict[str, Any]]


def settings(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """The model and host the written parts use; part of the pipeline's settings hash, so a new model rewrites them."""
    c = (cfg or {}).get("llm", {})
    host = os.environ.get("OLLAMA_HOST") or c.get("host") or DEFAULT_HOST
    if not host.startswith("http"):
        host = "http://" + host   # OLLAMA_HOST is often given as host:port
    return {"backend": "ollama",
            "model": os.environ.get("GOREPORT_LLM_MODEL") or c.get("model") or DEFAULT_MODEL,
            "host": host.rstrip("/"),
            "timeout": int(os.environ.get("GOREPORT_LLM_TIMEOUT") or c.get("timeout") or 600)}


def author(cfg: dict[str, Any] | None = None) -> str:
    """Who wrote a cached text, stored next to it."""
    return f"{settings(cfg)['model']} via Ollama"


def _post(url: str, body: dict[str, Any], timeout: int) -> dict[str, Any]:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Ollama answered {e.code}: {e.read()[:300].decode(errors='replace')}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Ollama isn't reachable at {url} ({e.reason})") from e


def runner(cfg: dict[str, Any] | None = None, schema: dict[str, Any] | None = None, post=_post) -> Runner:
    """A function prompt -> dict that matches `schema`. Raises RuntimeError when Ollama can't be reached or answers
    with something that isn't JSON; callers treat that as "couldn't write" and keep what is cached."""
    from .coach_writer import SCHEMA

    s = settings(cfg)

    def run(prompt: str) -> dict[str, Any]:
        out = post(f"{s['host']}/api/chat", {
            "model": s["model"],
            "messages": [{"role": "user", "content": prompt}],
            "format": schema or SCHEMA,
            "stream": False,
            "think": False,   # thinking models (qwen3) would spend minutes reasoning before every short answer
            "options": {"temperature": TEMPERATURE, "num_ctx": NUM_CTX},
        }, s["timeout"])
        text = (out.get("message") or {}).get("content", "")
        try:
            got = json.loads(text)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"{s['model']} returned no JSON: {text[:300]}") from e
        if not isinstance(got, dict):
            raise RuntimeError(f"{s['model']} returned {type(got).__name__}, not an object")
        return got

    return run
