"""The step runner: redo only what changed, cascade through file hashes, adopt old outputs."""

import json
from pathlib import Path

from goreport.pipeline import Ctx, Step, run_pipeline, why_stale


def _setup(tmp_path: Path):
    """Two toy steps: 'a' copies the game file, 'b' upper-cases a's output."""
    data = tmp_path / "data"
    (data / "games").mkdir(parents=True)
    games = []
    for gid in ("g1", "g2"):
        (data / "games" / f"{gid}.json").write_text(json.dumps({"x": gid}))
        games.append({"game_id": gid, "source": {"filename": f"{gid}.sgf"}})
    calls: list[tuple[str, list[str]]] = []
    a_out = lambda ctx, g: data / "a" / f"{g['game_id']}.txt"   # noqa: E731
    b_out = lambda ctx, g: data / "b" / f"{g['game_id']}.txt"   # noqa: E731

    def run_a(ctx, gs):
        calls.append(("a", [g["game_id"] for g in gs]))
        for g in gs:
            p = a_out(ctx, g)
            p.parent.mkdir(exist_ok=True)
            p.write_text((data / "games" / f"{g['game_id']}.json").read_text())

    def run_b(ctx, gs):
        calls.append(("b", [g["game_id"] for g in gs]))
        for g in gs:
            p = b_out(ctx, g)
            p.parent.mkdir(exist_ok=True)
            p.write_text(a_out(ctx, g).read_text().upper())

    from goreport.pipeline import hash_file
    steps = [
        Step("a", True, ["pipeline.py"], settings=lambda ctx: {"v": ctx.cfg["v"]},
             inputs=lambda ctx, g: {"game": hash_file(data / "games" / f"{g['game_id']}.json")},
             outputs=lambda ctx, g: [a_out(ctx, g)], run=run_a),
        Step("b", True, ["pipeline.py"],
             inputs=lambda ctx, g: {"a": hash_file(a_out(ctx, g))},
             outputs=lambda ctx, g: [b_out(ctx, g)], run=run_b),
    ]
    ctx = Ctx({"paths": {"data_dir": "data"}, "v": 1}, tmp_path, games, log=lambda *a: None)
    return ctx, steps, games, calls, data


def test_first_run_does_everything_then_nothing(tmp_path):
    ctx, steps, games, calls, _ = _setup(tmp_path)
    run_pipeline(ctx, steps, games)
    assert calls == [("a", ["g1", "g2"]), ("b", ["g1", "g2"])]
    calls.clear()
    assert run_pipeline(ctx, steps, games) == []
    assert calls == []


def test_changed_input_redoes_that_game_and_cascades(tmp_path):
    ctx, steps, games, calls, data = _setup(tmp_path)
    run_pipeline(ctx, steps, games)
    calls.clear()
    (data / "games" / "g2.json").write_text(json.dumps({"x": "changed"}))
    assert why_stale(ctx, steps[0], games[1]) == "input changed: game"
    run_pipeline(ctx, steps, games)
    assert calls == [("a", ["g2"]), ("b", ["g2"])]


def test_same_output_stops_the_cascade(tmp_path):
    ctx, steps, games, calls, _ = _setup(tmp_path)
    run_pipeline(ctx, steps, games)
    calls.clear()
    run_pipeline(ctx, steps, games, redo={"a"})
    assert calls == [("a", ["g1", "g2"])]   # a's outputs are identical, so b stays


def test_settings_change_and_until(tmp_path):
    ctx, steps, games, calls, _ = _setup(tmp_path)
    run_pipeline(ctx, steps, games)
    calls.clear()
    ctx.cfg["v"] = 2
    assert why_stale(ctx, steps[0], games[0]) == "settings changed"
    run_pipeline(ctx, steps, games, until="a")
    assert calls == [("a", ["g1", "g2"])]


def test_existing_outputs_are_adopted_not_rerun(tmp_path):
    ctx, steps, games, calls, data = _setup(tmp_path)
    for sub in ("a", "b"):
        (data / sub).mkdir()
        for g in games:
            (data / sub / f"{g['game_id']}.txt").write_text("old")
    done = run_pipeline(ctx, steps, games)
    assert calls == [] and {d[2] for d in done} == {"adopted existing output"}
    assert run_pipeline(ctx, steps, games) == []


def test_plan_writes_nothing(tmp_path):
    ctx, steps, games, calls, data = _setup(tmp_path)
    done = run_pipeline(ctx, steps, games, plan_only=True)
    assert calls == [] and not (data / "runs").exists()
    assert [d[0] for d in done] == ["a", "a", "b", "b"]


def test_a_step_can_refuse_to_adopt(tmp_path):
    ctx, steps, games, calls, data = _setup(tmp_path)
    steps[1].adopt = False
    for sub in ("a", "b"):
        (data / sub).mkdir()
        for g in games:
            (data / sub / f"{g['game_id']}.txt").write_text("old")
    run_pipeline(ctx, steps, games)
    assert calls == [("b", ["g1", "g2"])]


def test_a_step_that_marks_a_game_failed_is_retried(tmp_path):
    ctx, steps, games, calls, _ = _setup(tmp_path)
    steps[1].adopt = False
    ctx.failed.add(("b", "g2"))
    run_pipeline(ctx, steps, games)
    ctx.failed.clear()
    calls.clear()
    run_pipeline(ctx, steps, games)
    assert calls == [("b", ["g2"])]


def test_goreport_steps_split_explain_into_notes_and_summary():
    from goreport.pipeline import ALIASES, LLM_STEPS, STEPS, goreport_steps
    assert STEPS[STEPS.index("sente") + 1:] == ["notes", "summary", "themes", "render"]
    assert [s.name for s in goreport_steps()] == STEPS
    assert LLM_STEPS == {"notes", "summary", "themes"} and ALIASES["explain"] == ["notes", "summary"]
    code = {s.name: s.code for s in goreport_steps()}
    assert "game_summary.py" not in code["notes"] and "game_summary.py" in code["summary"]


def test_changing_summary_code_reruns_summary_and_render_only(tmp_path):
    """notes -> summary (reads notes) -> themes (reads notes) -> render (reads all three), like goreport's steps."""
    data = tmp_path / "data"
    (data / "games").mkdir(parents=True)
    games = [{"game_id": "g1", "source": {"filename": "g1.sgf"}}]
    (data / "games" / "g1.json").write_text("{}")
    calls: list[str] = []
    out = lambda name: data / name / "g1.txt"   # noqa: E731
    from goreport.pipeline import hash_file

    def runner(name, src):
        def run(ctx, gs):
            calls.append(name)
            out(name).parent.mkdir(exist_ok=True)
            text = "|".join(out(s).read_text() for s in src) if src else "x"
            out(name).write_text(f"{name}:{text}:{ctx.cfg['summary_rules'] if name == 'summary' else ''}")
        return run

    def step(name, src):
        return Step(name, True, ["pipeline.py"],
                    settings=(lambda ctx: {"rules": ctx.cfg["summary_rules"]}) if name == "summary" else (lambda ctx: {}),
                    inputs=lambda ctx, g: {s: hash_file(out(s)) for s in src},
                    outputs=lambda ctx, g: [out(name)], run=runner(name, src))

    steps = [step("notes", []), step("summary", ["notes"]), step("themes", ["notes"]),
             step("render", ["notes", "summary", "themes"])]
    ctx = Ctx({"paths": {"data_dir": "data"}, "summary_rules": 1}, tmp_path, games, log=lambda *a: None)
    run_pipeline(ctx, steps, games)
    assert calls == ["notes", "summary", "themes", "render"]
    calls.clear()
    ctx.cfg["summary_rules"] = 2      # only the summary step's produced_by changes
    run_pipeline(ctx, steps, games)
    assert calls == ["summary", "render"]
