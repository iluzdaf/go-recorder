import json

import pytest

from goreport import llm


def test_settings_take_the_environment_over_the_config(monkeypatch):
    monkeypatch.delenv("GOREPORT_LLM_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    assert llm.settings({})["model"] == llm.DEFAULT_MODEL
    assert llm.settings({"llm": {"model": "a:7b"}})["model"] == "a:7b"
    monkeypatch.setenv("GOREPORT_LLM_MODEL", "b:14b")
    monkeypatch.setenv("OLLAMA_HOST", "0.0.0.0:11434")
    s = llm.settings({"llm": {"model": "a:7b"}})
    assert s["model"] == "b:14b" and s["host"] == "http://0.0.0.0:11434"
    assert llm.author({}) == "b:14b via Ollama"


def test_runner_asks_ollama_for_json_that_matches_the_schema(monkeypatch):
    monkeypatch.delenv("GOREPORT_LLM_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    sent = {}

    def post(url, body, timeout):
        sent.update(url=url, body=body)
        return {"message": {"content": json.dumps({"summary": "A calm game."})}}

    schema = {"type": "object", "properties": {"summary": {"type": "string"}}}
    out = llm.runner({"llm": {"model": "m:12b"}}, schema=schema, post=post)("Write it.")
    assert out == {"summary": "A calm game."}
    assert sent["url"] == "http://localhost:11434/api/chat"
    assert sent["body"]["model"] == "m:12b" and sent["body"]["format"] == schema and sent["body"]["stream"] is False and sent["body"]["think"] is False
    assert sent["body"]["messages"] == [{"role": "user", "content": "Write it."}]


def test_runner_refuses_an_answer_that_is_not_a_json_object():
    run = llm.runner({}, post=lambda url, body, timeout: {"message": {"content": "Sure! Here it is"}})
    with pytest.raises(RuntimeError, match="no JSON"):
        run("x")
    run = llm.runner({}, post=lambda url, body, timeout: {"message": {"content": "[1, 2]"}})
    with pytest.raises(RuntimeError, match="not an object"):
        run("x")


def test_unreachable_ollama_is_a_runtime_error():
    s = llm.settings({"llm": {"host": "http://127.0.0.1:9", "timeout": 2}})
    with pytest.raises(RuntimeError, match="isn't reachable"):
        llm._post(f"{s['host']}/api/chat", {}, s["timeout"])


def _fact():
    line = [{"move": "D4", "color": "B", "captures": []}, {"move": "E5", "color": "W", "captures": []}]
    return {"size": 9, "best_line": line, "punish_line": line[:1]}


def test_a_malformed_answer_is_sent_back_not_crashed_on():
    from goreport.coach_writer import malformed
    good = {"lesson": "l", "text": "t", "best_len": 2, "punish_len": 0, "extra_marks": ["C3"], "group_stones": []}
    assert malformed(good, _fact()) == []
    bad = dict(good, best_len="2", punish_len=5, extra_marks=["at L10", "", "Z4", "J9"], group_stones="D4")
    errs = malformed(bad, _fact())
    assert "best_len must be a whole number from 0 to 2" in errs and "punish_len must be a whole number from 0 to 1" in errs
    assert "extra_marks must hold board points like D4 only, not: at L10, , Z4" in errs
    assert "group_stones must be a list of points" in errs
    long = dict(good, lesson="You played B6 to connect your stones, but this was too slow because the area is small.")
    assert any(e.startswith("lesson is 17 words") for e in malformed(long, _fact()))


def test_notes_written_before_the_llm_goes_away_are_kept(tmp_path, monkeypatch):
    from goreport import coach_writer
    facts = [{"game_id": "g", "move_number": m} for m in (1, 2)]
    calls = []

    def runner(prompt):
        calls.append(prompt)
        if len(calls) > 1:
            raise RuntimeError("timed out")
        return {"lesson": "l", "text": "t"}

    for name, fn in (("malformed", lambda n, f: []), ("validate", lambda n, f: []), ("prompt_for", lambda *a: "p"),
                     ("from_answer", lambda a, f: (dict(a), [])),
                     ("facts_hash", lambda f, r: "h")):
        monkeypatch.setattr(coach_writer, name, fn)
    path = tmp_path / "notes.json"
    with pytest.raises(RuntimeError):
        coach_writer.write_notes(facts, path, runner, "m via Ollama", log=lambda *a: None)
    assert [n["move_number"] for n in json.loads(path.read_text())] == [1]
