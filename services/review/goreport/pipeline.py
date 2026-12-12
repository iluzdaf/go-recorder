"""Run goreport as a pipeline of steps that only redo what changed.

  python -m goreport run [id|filename ...] [--latest N] [--all] [--plan] [--until STEP] [--redo STEP ...] [--force]
                         [--no-notes]      # --no-notes skips notes, summary and themes (no LLM); pages use the cache

Steps, in order (idea from go-dunce, github.com/saxonthune/go-dunce; no code taken from it):

  analyze   per game   KataGo over every move              -> data/analysis/<game>.json
  derive    all games  move rows (point loss, phase, ...)  -> data/derived/moves.jsonl, games.jsonl
  deep      per game   ownership around costly moves       -> data/deep/<game>.json
  patterns  all games  Kifu-Sensei detectors               -> data/derived/patterns.jsonl
  safety    per game   groups left weak (20k playouts)     -> data/safety/<game>.json
  sente     per game   sente/gote moments                  -> data/sente/<game>.json
  notes     per game   LLM writes the move notes           -> data/derived/game_notes/, group_notes/, sente_notes/
                                                              (+ data/derived/notes/<game>.json)
  summary   per game   LLM writes "how the game went"      -> data/derived/game_summaries/ (+ data/derived/summary/<game>.json)
  themes    per game   LLM picks a theme for "Other" moves -> data/derived/game_themes/<game>.json
  render    per game   the game page, from what is cached  -> reports/games/<page>.html

Each step leaves a manifest in data/runs/<game>/<step>.json (data/runs/_all/<step>.json for all-games steps):

  produced_by  a hash of the step's source files, plus the settings it ran with (model, visits, ...)
  inputs       a hash of every file (or slice of a file) the step read

A step is redone when its output is missing, its code or settings changed, or any input changed. Because
inputs are hashed from the files themselves, a redone step whose output comes out the same doesn't redo the
steps after it. LLM calls keep their own cache by facts hash (coach_writer.py), so redoing `notes` or `summary` only
asks the LLM again for text whose facts or rules changed. If the LLM can't be reached, the step leaves no manifest
and is tried again on the next run. `--until explain` / `--redo explain` mean both notes and summary.

Outputs that exist from before the pipeline have no manifest. For the engine steps the first run adopts them
(writes a manifest, runs nothing), since nothing says which code built them and redoing them is slow; use
--redo STEP or --force to redo them. Game reports are cheap, so an old report is rebuilt instead of adopted.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

STEPS = ["analyze", "derive", "deep", "patterns", "safety", "sente", "notes", "summary", "themes", "render"]
LLM_STEPS = {"notes", "summary", "themes"}
ALIASES = {"explain": ["notes", "summary"]}   # the step these two replaced
ALL = "_all"


# ---------- hashing -------------------------------------------------------------------

def _h(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


def hash_file(p: Path) -> str | None:
    return _h(p.read_bytes()) if p.exists() else None


def hash_obj(o: Any) -> str:
    return _h(json.dumps(o, sort_keys=True, ensure_ascii=False, default=str).encode())


def hash_code(pkg: Path, names: list[str]) -> str:
    """One hash over the step's source files (a directory counts all files in it)."""
    h = hashlib.sha256()
    for n in names:
        p = pkg / n
        files = sorted(q for q in p.rglob("*") if q.is_file() and "__pycache__" not in q.parts) if p.is_dir() else [p]
        for q in files:
            h.update(str(q.relative_to(pkg)).encode())
            h.update(q.read_bytes() if q.exists() else b"<missing>")
    return h.hexdigest()[:16]


# ---------- manifests -----------------------------------------------------------------

@dataclass
class Step:
    name: str
    per_game: bool
    code: list[str]                                           # source files, relative to goreport/
    settings: Callable[["Ctx"], dict] = lambda ctx: {}        # what it ran with
    inputs: Callable[["Ctx", dict | None], dict[str, str | None]] = lambda ctx, g: {}
    outputs: Callable[["Ctx", dict | None], list[Path]] = lambda ctx, g: []
    run: Callable[["Ctx", list[dict]], None] = lambda ctx, games: None   # games = [] for all-games steps
    adopt: bool = True          # take over an output made before the pipeline; False = rebuild it (cheap steps)


@dataclass
class Ctx:
    cfg: dict
    root: Path
    games: list[dict]                       # every ingested game
    write_notes: bool = True
    log: Callable[[str], Any] = print
    _slices: dict[str, dict[str, str]] = field(default_factory=dict)
    _baselines: dict[int, str] = field(default_factory=dict)
    failed: set[tuple[str, str]] = field(default_factory=set)   # (step, game_id) a step couldn't finish this run
    _rows: list[dict] | None = None

    @property
    def data(self) -> Path:
        return self.root / self.cfg["paths"]["data_dir"]

    @property
    def pkg(self) -> Path:
        return Path(__file__).resolve().parent

    def slice_hash(self, jsonl: Path, gid: str) -> str | None:
        """Hash of one game's lines in a shared .jsonl file (moves.jsonl, patterns.jsonl)."""
        key = str(jsonl)
        if key not in self._slices:
            by: dict[str, hashlib._Hash] = {}
            if jsonl.exists():
                for line in jsonl.open():
                    g = json.loads(line)["game_id"]
                    by.setdefault(g, hashlib.sha256()).update(line.encode())
            self._slices[key] = {g: h.hexdigest()[:16] for g, h in by.items()}
        return self._slices[key].get(gid)

    def baseline_hash(self, size: int) -> str:
        """The "your usual / players at your level" accuracies a game page shows for this board size, as shown
        (whole numbers), so a page is only rebuilt when a number on it would change."""
        if size not in self._baselines:
            from .game_report import baselines
            if self._rows is None:
                p = self.data / "derived" / "moves.jsonl"
                self._rows = [json.loads(line) for line in p.open()] if p.exists() else []
            b = baselines(self._rows, size)
            self._baselines[size] = hash_obj({w: {k: (None if v is None else round(v)) for k, v in d.items()}
                                              for w, d in b.items()})
        return self._baselines[size]

    def forget(self) -> None:
        self._slices.clear()
        self._baselines.clear()
        self._rows = None


def manifest_path(ctx: Ctx, step: Step, g: dict | None) -> Path:
    return ctx.data / "runs" / (g["game_id"] if g else ALL) / f"{step.name}.json"


def produced_by(ctx: Ctx, step: Step) -> dict[str, Any]:
    return {"step": step.name, "code": hash_code(ctx.pkg, step.code), "settings": step.settings(ctx)}


def why_stale(ctx: Ctx, step: Step, g: dict | None) -> str | None:
    """None when the step's output is up to date, else a short reason. 'adopt' = output exists, no manifest yet."""
    outs = step.outputs(ctx, g)
    if any(not p.exists() for p in outs):
        return "no output yet"
    mp = manifest_path(ctx, step, g)
    if not mp.exists():
        return "adopt" if step.adopt else "built before the pipeline"
    m = json.loads(mp.read_text())
    pb = produced_by(ctx, step)
    if m.get("produced_by", {}).get("code") != pb["code"]:
        return "code changed"
    if m.get("produced_by", {}).get("settings") != pb["settings"]:
        return "settings changed"
    now = step.inputs(ctx, g)
    old = m.get("inputs", {})
    changed = sorted(k for k in set(now) | set(old) if now.get(k) != old.get(k))
    if changed:
        return "input changed: " + ", ".join(changed)
    return None


def write_manifest(ctx: Ctx, step: Step, g: dict | None) -> None:
    mp = manifest_path(ctx, step, g)
    mp.parent.mkdir(parents=True, exist_ok=True)
    m = {"step": step.name, "game_id": g["game_id"] if g else None, "produced_by": produced_by(ctx, step),
         "inputs": step.inputs(ctx, g),
         "outputs": [str(p.relative_to(ctx.root)) if p.is_relative_to(ctx.root) else str(p) for p in step.outputs(ctx, g)],
         "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    tmp = mp.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, indent=1))
    tmp.replace(mp)


def run_pipeline(ctx: Ctx, steps: list[Step], selected: list[dict], until: str | None = None,
                 redo: set[str] | None = None, plan_only: bool = False) -> list[tuple[str, str, str]]:
    """Run the steps in order for the selected games. Returns what was done: (step, game or 'all games', reason)."""
    redo = redo or set()
    done: list[tuple[str, str, str]] = []
    names = [s.name for s in steps]
    last = names.index(until) if until else len(steps) - 1
    for step in steps[:last + 1]:
        targets = selected if step.per_game else [None]
        todo, adopt = [], []
        for g in targets:
            why = "asked to redo" if step.name in redo else why_stale(ctx, step, g)
            if why == "adopt":
                adopt.append(g)
            elif why:
                todo.append((g, why))
        label = lambda g: g["source"]["filename"] if g else "all games"  # noqa: E731
        for g in adopt:
            if not plan_only:
                write_manifest(ctx, step, g)
            done.append((step.name, label(g), "adopted existing output"))
        if not todo:
            continue
        for g, why in todo:
            ctx.log(f"{step.name:9} {label(g)}: {why}")
            done.append((step.name, label(g), why))
        if plan_only:
            continue
        step.run(ctx, [g for g, _ in todo if g])
        ctx.forget()
        for g, _ in todo:
            if (step.name, g["game_id"] if g else ALL) in ctx.failed:
                ctx.log(f"{step.name:9} {label(g)}: not finished, will retry next run")
            elif all(p.exists() for p in step.outputs(ctx, g)):
                write_manifest(ctx, step, g)
            else:
                ctx.log(f"{step.name:9} {label(g)}: no output written, will retry next run")
    return done


# ---------- goreport's steps ----------------------------------------------------------

def _game_file(ctx: Ctx, g: dict) -> Path:
    return ctx.data / "games" / f"{g['game_id']}.json"


def _per_game(ctx: Ctx, sub: str, g: dict) -> Path:
    return ctx.data / sub / f"{g['game_id']}.json"


def _moves(ctx: Ctx) -> Path:
    return ctx.data / "derived" / "moves.jsonl"


def _patterns(ctx: Ctx) -> Path:
    return ctx.data / "derived" / "patterns.jsonl"


def _katago(cfg: dict, *keys: str) -> dict:
    k = cfg.get("katago", {})
    return {key: (Path(k[key]).name if key.endswith("model") and k.get(key) else k.get(key)) for key in keys}


def _run_analyze(ctx: Ctx, games: list[dict]) -> None:
    from .cli import cmd_analyze
    # all at once: one engine start, and both sides of a shared game share one search (analyze_games)
    cmd_analyze(ctx.cfg, force=True, ids=[g["game_id"] for g in games])


def _run_derive(ctx: Ctx, games: list[dict]) -> None:
    from .cli import cmd_derive
    cmd_derive(ctx.cfg)


def _run_deep(ctx: Ctx, games: list[dict]) -> None:
    from .cli import write_json
    from .deep import run_deep
    from .katago import Engine, katago_version
    k = ctx.cfg["katago"]
    rows: dict[str, list] = {}
    for line in _moves(ctx).open():
        r = json.loads(line)
        rows.setdefault(r["game_id"], []).append(r)
    for g in games:   # run_deep only adds missing turns, so start each redone game from scratch
        _per_game(ctx, "deep", g).unlink(missing_ok=True)
    meta = {"name": "katago", "version": katago_version(k["binary"]), "model": Path(k["model"]).name}
    engine = Engine(k["binary"], Path(k["config"]), Path(k["model"]), k["visits"])
    try:
        run_deep(games, rows, engine, k["rules"], ctx.data / "deep", write_json, meta)
    finally:
        engine.close()


def _run_patterns(ctx: Ctx, games: list[dict]) -> None:
    from .patterns import run_patterns
    run_patterns(ctx.data, ctx.games)


def _run_safety(ctx: Ctx, games: list[dict]) -> None:
    from .safety import run_safety
    run_safety(ctx.cfg, ctx.root, games, force=True, log=ctx.log)


def _run_sente(ctx: Ctx, games: list[dict]) -> None:
    from .sente import run_sente
    run_sente(ctx.cfg, ctx.root, games, force=True, log=ctx.log)


def _report_path(ctx: Ctx, g: dict) -> Path:
    from .game_report import page_name
    return ctx.root / "reports" / "games" / page_name(g)


NOTE_DIRS = ["game_notes", "group_notes", "sente_notes"]
SUMMARY_DIRS = ["game_summaries"]


def _derived(ctx: Ctx, sub: str, g: dict) -> Path:
    return ctx.data / "derived" / sub / f"{g['game_id']}.json"


class _Tee(io.TextIOBase):
    def __init__(self, out):
        self.out, self.seen = out, []

    def write(self, text):
        self.seen.append(text)
        return self.out.write(text)

    def flush(self):
        self.out.flush()


def _write_text(ctx: Ctx, games: list[dict], step: str, summary: bool, dirs: list[str]) -> None:
    """Write each game's move notes (summary=False) or its summary. A game gets its marker file (so the step counts
    as done) only when nothing failed to write; a failed LLM call is tried again on the next run."""
    from .cli import write_json
    from .game_report import run_game_reports
    for g in games:
        tee = _Tee(sys.stdout)
        with contextlib.redirect_stdout(tee):
            run_game_reports(ctx.cfg, ctx.root, ctx.games, [g], True, pages=False, summary=summary)
        if "couldn't" in "".join(tee.seen):
            _derived(ctx, step, g).unlink(missing_ok=True)
            ctx.failed.add((step, g["game_id"]))
            continue
        write_json(_derived(ctx, step, g), {"game_id": g["game_id"],
                                            "files": {d: hash_file(_derived(ctx, d, g)) for d in dirs}})


def _run_notes(ctx: Ctx, games: list[dict]) -> None:
    _write_text(ctx, games, "notes", False, NOTE_DIRS)


def _run_summary(ctx: Ctx, games: list[dict]) -> None:
    _write_text(ctx, games, "summary", True, SUMMARY_DIRS)


def _run_themes(ctx: Ctx, games: list[dict]) -> None:
    from .coach_writer import claude_cli
    from .game_report import _game_patterns
    from .themes import SCHEMA, run_themes_game
    try:
        runner = claude_cli(ctx.cfg.get("coach", {}).get("model"), schema=SCHEMA)
    except Exception as e:  # noqa: BLE001
        ctx.log(f"themes: {e}; skipped")
        return
    rows: dict[str, list] = {}
    for line in _moves(ctx).open():
        r = json.loads(line)
        rows.setdefault(r["game_id"], []).append(r)
    for g in games:
        gid = g["game_id"]
        tee = _Tee(sys.stdout)
        with contextlib.redirect_stdout(tee):
            run_themes_game(ctx.data, g, rows.get(gid, []), _game_patterns(ctx.data, gid), runner)
        if "couldn't" in "".join(tee.seen):   # picks so far stay cached; the step is tried again next run
            ctx.failed.add(("themes", gid))


def _run_render(ctx: Ctx, games: list[dict]) -> None:
    from .game_report import run_game_reports
    run_game_reports(ctx.cfg, ctx.root, ctx.games, games, False)


def _game_inputs(ctx: Ctx, g: dict) -> dict[str, str | None]:
    return {"game": hash_file(_game_file(ctx, g)), "analysis": hash_file(_per_game(ctx, "analysis", g)),
            "moves": ctx.slice_hash(_moves(ctx), g["game_id"])}


def _explain_inputs(ctx: Ctx, g: dict) -> dict[str, str | None]:
    return {**_game_inputs(ctx, g),
            "deep": hash_file(_per_game(ctx, "deep", g)),
            "patterns": ctx.slice_hash(_patterns(ctx), g["game_id"]),
            "safety": hash_file(_per_game(ctx, "safety", g)),
            "sente": hash_file(_per_game(ctx, "sente", g))}


def goreport_steps() -> list[Step]:
    return [
        Step("analyze", True, ["analyze.py", "katago.py"],
             settings=lambda ctx: _katago(ctx.cfg, "model", "human_model", "visits", "rules"),
             inputs=lambda ctx, g: {"game": hash_file(_game_file(ctx, g))},
             outputs=lambda ctx, g: [_per_game(ctx, "analysis", g)],
             run=_run_analyze),
        Step("derive", False, ["metrics.py"],
             inputs=lambda ctx, g: {"analysis": hash_obj(sorted((p.name, hash_file(p))
                                                               for p in (ctx.data / "analysis").glob("*.json"))),
                                    "games": hash_obj(sorted((p.name, hash_file(p))
                                                             for p in (ctx.data / "games").glob("*.json")))},
             outputs=lambda ctx, g: [_moves(ctx), ctx.data / "derived" / "games.jsonl"],
             run=_run_derive),
        Step("deep", True, ["deep.py", "katago.py"],
             settings=lambda ctx: _katago(ctx.cfg, "model", "rules"),
             inputs=lambda ctx, g: {"game": hash_file(_game_file(ctx, g)), "moves": ctx.slice_hash(_moves(ctx), g["game_id"]),
                                    "analysis": hash_file(_per_game(ctx, "analysis", g))},
             outputs=lambda ctx, g: [_per_game(ctx, "deep", g)],
             run=_run_deep),
        Step("patterns", False, ["patterns.py", "kifusensei"],
             inputs=lambda ctx, g: {"moves": hash_file(_moves(ctx)),
                                    "deep": hash_obj(sorted((p.name, hash_file(p)) for p in (ctx.data / "deep").glob("*.json")))},
             outputs=lambda ctx, g: [_patterns(ctx)],
             run=_run_patterns),
        Step("safety", True, ["safety.py", "playouts.py", "board.py", "katago.py"],
             settings=lambda ctx: _katago(ctx.cfg, "model", "human_model", "visits", "rules"),
             inputs=_game_inputs,
             outputs=lambda ctx, g: [_per_game(ctx, "safety", g)],
             run=_run_safety),
        Step("sente", True, ["sente.py", "board.py", "katago.py"],
             settings=lambda ctx: _katago(ctx.cfg, "model", "rules"),
             inputs=_game_inputs,
             outputs=lambda ctx, g: [_per_game(ctx, "sente", g)],
             run=_run_sente),
        Step("notes", True, ["game_report.py", "coach.py", "coach_writer.py", "safety_notes.py",
                             "sente_notes.py", "proverb.py", "themes.py", "report_why.py", "prompts"],
             settings=lambda ctx: {"coach": ctx.cfg.get("coach", {})},
             inputs=_explain_inputs,
             outputs=lambda ctx, g: [_derived(ctx, "notes", g)],
             run=_run_notes),
        Step("summary", True, ["game_report.py", "game_summary.py", "coach_writer.py", "prompts"],
             settings=lambda ctx: {"coach": ctx.cfg.get("coach", {})},
             inputs=lambda ctx, g: {**_explain_inputs(ctx, g), "notes": hash_file(_derived(ctx, "notes", g))},
             outputs=lambda ctx, g: [_derived(ctx, "summary", g)],
             run=_run_summary),
        Step("themes", True, ["themes.py", "report_why.py", "coach.py"],
             settings=lambda ctx: {"coach": ctx.cfg.get("coach", {})},
             inputs=lambda ctx, g: {"game": hash_file(_game_file(ctx, g)),
                                    "moves": ctx.slice_hash(_moves(ctx), g["game_id"]),
                                    "patterns": ctx.slice_hash(_patterns(ctx), g["game_id"]),
                                    "deep": hash_file(_per_game(ctx, "deep", g)),
                                    "notes": hash_file(_derived(ctx, "game_notes", g))},
             outputs=lambda ctx, g: [_derived(ctx, "game_themes", g)],
             run=_run_themes, adopt=False),
        Step("render", True, ["game_report.py", "game_summary.py", "coach.py", "coach_writer.py", "safety_notes.py",
                              "sente_notes.py", "proverb.py", "board_svg.py", "themes.py", "report_why.py"],
             inputs=lambda ctx, g: {**_game_inputs(ctx, g),
                                    "deep": hash_file(_per_game(ctx, "deep", g)),
                                    "patterns": ctx.slice_hash(_patterns(ctx), g["game_id"]),
                                    "safety": hash_file(_per_game(ctx, "safety", g)),
                                    "sente": hash_file(_per_game(ctx, "sente", g)),
                                    **{d: hash_file(_derived(ctx, d, g)) for d in NOTE_DIRS + SUMMARY_DIRS + ["game_themes"]},
                                    "baselines": ctx.baseline_hash(g["board_size"])},
             outputs=lambda ctx, g: [_report_path(ctx, g)],
             run=_run_render, adopt=False),
    ]
