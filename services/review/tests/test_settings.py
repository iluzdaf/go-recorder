from goreport.settings import DEFAULTS, ROOT, load, missing_files


def test_defaults_are_relative_to_the_service_folder():
    cfg = load({})
    assert cfg["paths"]["data_dir"] == "data"
    assert cfg["katago"]["model"] == str(ROOT / DEFAULTS["KATAGO_MODEL"])
    assert cfg["katago"]["visits"] == 100 and cfg["katago"]["rules"] == "japanese"
    assert cfg["player"]["default_rank"] == "20k"


def test_the_environment_wins_and_an_empty_human_model_turns_it_off():
    cfg = load({"KATAGO_MODEL": "/opt/katago/kata1.bin.gz", "KATAGO_VISITS": "200", "KATAGO_HUMAN_MODEL": "",
                "GOREPORT_DATA_DIR": "/tmp/review"})
    assert cfg["katago"]["model"] == "/opt/katago/kata1.bin.gz" and cfg["katago"]["visits"] == 200
    assert cfg["katago"]["human_model"] is None and cfg["paths"]["data_dir"] == "/tmp/review"


def test_missing_files_names_what_is_not_there(tmp_path):
    (tmp_path / "a.cfg").write_text("")
    cfg = load({"KATAGO_BINARY": "no-such-katago", "KATAGO_CONFIG": str(tmp_path / "a.cfg"),
                "KATAGO_MODEL": str(tmp_path / "m.bin.gz"), "KATAGO_HUMAN_MODEL": ""})
    assert missing_files(cfg) == ["no-such-katago", str(tmp_path / "m.bin.gz")]
