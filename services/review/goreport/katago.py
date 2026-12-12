"""Thin wrapper around `katago analysis` (JSON over stdin/stdout).

Adapted from social-go-leaderboards' KataGoAnalysisEngine, but sends many games at once
and collects responses by id so KataGo can batch them on the GPU.
"""

from __future__ import annotations

import json
import subprocess
import threading
from collections import defaultdict
from pathlib import Path
from typing import Any


def katago_version(binary: str) -> str:
    out = subprocess.run([binary, "version"], capture_output=True, text=True).stdout
    return out.splitlines()[0].strip() if out else "unknown"


class Engine:
    def __init__(self, binary: str, config: Path, model: Path, visits: int,
                 human_model: Path | None = None, threads: int = 32, search_threads: int = 2,
                 batch: int = 128):
        self.visits = visits
        self.has_human = human_model is not None
        overrides = ",".join([
            f"maxVisits={visits}",
            f"numAnalysisThreads={threads}",
            f"numSearchThreadsPerAnalysisThread={search_threads}",
            f"nnMaxBatchSize={batch}",
            "logToStderr=false",
            "reportAnalysisWinratesAs=BLACK",
        ])
        cmd = [binary, "analysis", "-config", str(config), "-model", str(model),
               "-override-config", overrides]
        if human_model:
            cmd += ["-human-model", str(human_model)]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1)
        self._responses: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._errors: dict[str, str] = {}
        self._lock = threading.Condition()
        self._write = threading.Lock()   # several games can share one engine from different threads
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        assert self.proc.stdout
        for line in self.proc.stdout:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            with self._lock:
                if "error" in r:
                    self._errors[r.get("id", "?")] = r["error"]
                elif "warning" not in r and not r.get("isDuringSearch"):
                    self._responses[r["id"]].append(r)
                self._lock.notify_all()
        with self._lock:
            self._errors["__eof__"] = "KataGo exited"
            self._lock.notify_all()

    def submit(self, request: dict[str, Any]) -> None:
        assert self.proc.stdin
        line = json.dumps(request) + "\n"
        with self._write:
            self.proc.stdin.write(line)
            self.proc.stdin.flush()

    def wait(self, qid: str, expected: int) -> list[dict[str, Any]]:
        with self._lock:
            while len(self._responses[qid]) < expected:
                if qid in self._errors:
                    raise RuntimeError(f"KataGo error for {qid}: {self._errors[qid]}")
                if "__eof__" in self._errors:
                    raise RuntimeError("KataGo exited before answering")
                self._lock.wait()
            return sorted(self._responses.pop(qid), key=lambda r: r["turnNumber"])

    def close(self) -> None:
        if self.proc.stdin:
            self.proc.stdin.close()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
