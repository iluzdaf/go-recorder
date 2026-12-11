"""goreport: SGF kifus -> KataGo analysis -> report card.

  python -m goreport ingest     # SGFs -> data/games/*.json
  python -m goreport analyze    # KataGo -> data/analysis/*.json (skips games already analysed)
  python -m goreport derive     # -> data/derived/moves.jsonl, games.jsonl
  python -m goreport deep       # KataGo + ownership around your costliest moves -> data/deep/
  python -m goreport patterns   # Kifu-Sensei detectors -> data/derived/patterns.jsonl
  python -m goreport safety [id|filename ...] [--force]   # groups you left weak, scored by 20k playouts -> data/safety/
  python -m goreport sente [id|filename ...] [--force]    # answering moves that could wait, ignoring threats, ending in gote -> data/sente/
  python -m goreport coach      # checked facts for explaining your costliest mistakes -> data/derived/coach_facts.json
  python -m goreport report     # -> reports/report-card.html
  python -m goreport game [id|filename ...] [--latest N] [--all] [--no-notes]   # single-game reports -> reports/games/
  python -m goreport review <file.sgf> [--side B|W]   # a shared game reviewed for both players (or one side),
                        # estimating a player's strength when the SGF has no rank; then the pipeline below
  python -m goreport run [id|filename ...] [--latest N] [--all] [--plan] [--until STEP] [--redo STEP ...] [--force]
                        # the per-game steps as a pipeline that only redoes what changed (see pipeline.py)
  python -m goreport all
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
MIN_MOVES = 20


def load_config() -> dict[str, Any]:
    return tomllib.loads((ROOT / "config.toml").read_text())


def data_dir(cfg) -> Path:
    return ROOT / cfg["paths"]["data_dir"]


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1))
    tmp.replace(path)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text())


def load_games(cfg) -> list[dict[str, Any]]:
    d = data_dir(cfg) / "games"
    games = [read_json(p) for p in sorted(d.glob("*.json"))]
    return sorted(games, key=lambda g: (g["date"] or "", g["source"]["filename"]))


def cmd_ingest(cfg) -> None:
    from .ingest import load_game

    kifu = Path(cfg["paths"]["kifu_dir"]).expanduser()
    out = data_dir(cfg) / "games"
    out.mkdir(parents=True, exist_ok=True)
    seen: dict[str, dict] = {}
    skipped = []
    for p in sorted(kifu.glob("*.sgf")):
        try:
            g = load_game(p, cfg["player"]["aliases"], cfg["player"]["default_rank"])
        except Exception as e:  # noqa: BLE001
            skipped.append((p.name, f"parse error: {e}"))
            continue
        if not g["me"]["color"]:
            skipped.append((p.name, "you are not a named player"))
            continue
        if len(g["moves"]) < MIN_MOVES:
            skipped.append((p.name, f"only {len(g['moves'])} moves"))
            continue
        if g["game_id"] in seen:
            seen[g["game_id"]]["source"].setdefault("duplicates", []).append(p.name)
            skipped.append((p.name, f"duplicate of {seen[g['game_id']]['source']['filename']}"))
            continue
        seen[g["game_id"]] = g
    for old in out.glob("*.json"):
        if old.stem not in seen:
            old.unlink()
    for g in seen.values():
        write_json(out / f"{g['game_id']}.json", g)
    print(f"Ingested {len(seen)} games into {out.relative_to(ROOT)}")
    for name, why in skipped:
        print(f"  skipped {name}: {why}")
    write_json(data_dir(cfg) / "ingest_skipped.json", [{"filename": n, "reason": w} for n, w in skipped])


def cmd_analyze(cfg, force: bool = False, only: str | None = None, ids: list[str] | None = None) -> None:
    from .analyze import analyze_games
    from .katago import Engine, katago_version

    k = cfg["katago"]
    out = data_dir(cfg) / "analysis"
    human = (ROOT / k["human_model"]) if k.get("human_model") else None
    if human and not human.exists():
        print(f"human model {human} missing; continuing without it")
        human = None
    games = [g for g in load_games(cfg)
             if (force or not (out / f"{g['game_id']}.json").exists())
             and (not only or only in g["source"]["filename"] or only == g["game_id"])
             and (ids is None or g["game_id"] in ids)]
    if not games:
        print("Nothing to analyse.")
        return
    meta = {
        "name": "katago",
        "version": katago_version(k["binary"]),
        "model": Path(k["model"]).name,
        "human_model": human.name if human else None,
        "max_visits": k["visits"],
    }
    print(f"Analysing {len(games)} games with {meta['model']} @ {k['visits']} visits"
          f"{' + human model' if human else ''}")
    engine = Engine(k["binary"], Path(k["config"]), Path(k["model"]), k["visits"], human)
    try:
        analyze_games(games, engine, meta, k["rules"], out, write_json)
    finally:
        engine.close()


def cmd_deep(cfg) -> None:
    from collections import defaultdict

    from .deep import run_deep
    from .katago import Engine, katago_version

    k = cfg["katago"]
    d = data_dir(cfg)
    rows = defaultdict(list)
    with (d / "derived" / "moves.jsonl").open() as f:
        for line in f:
            r = json.loads(line)
            rows[r["game_id"]].append(r)
    meta = {"name": "katago", "version": katago_version(k["binary"]), "model": Path(k["model"]).name}
    engine = Engine(k["binary"], Path(k["config"]), Path(k["model"]), k["visits"])
    try:
        run_deep(load_games(cfg), rows, engine, k["rules"], d / "deep", write_json, meta)
    finally:
        engine.close()


def cmd_patterns(cfg) -> None:
    from .patterns import run_patterns

    run_patterns(data_dir(cfg), load_games(cfg))


def cmd_coach(cfg) -> None:
    from .coach import run_coach
    from .coach_writer import claude_cli, write_notes

    c = cfg.get("coach", {})
    facts_path = run_coach(data_dir(cfg), load_games(cfg), c.get("mistakes", 8))
    facts = read_json(facts_path)
    print(f"Coach facts for {len(facts)} confirmed mistakes written to {facts_path.relative_to(ROOT)}")
    try:
        runner = claude_cli(c.get("model"))
        notes = write_notes(facts, data_dir(cfg) / "derived" / "coach_notes.json", runner,
                            f"Claude ({c.get('model') or 'default model'}) via the pipeline")
        print(f"{len(notes)} explanations ready")
    except Exception as e:  # noqa: BLE001
        print(f"Couldn't write explanations: {e}\n  Existing explanations are kept. If this is a login problem, run `claude` "
              "in a terminal, sign in with /login, then run `python -m goreport coach` again.")


def cmd_derive(cfg) -> None:
    from .metrics import evaluate_game

    d = data_dir(cfg)
    rows_all, game_rows = [], []
    for g in load_games(cfg):
        ap = d / "analysis" / f"{g['game_id']}.json"
        if not ap.exists():
            continue
        rows = evaluate_game(g, read_json(ap))
        rows_all.extend(rows)
        mine = [r for r in rows if r["is_me"]]
        opp = [r for r in rows if not r["is_me"]]
        avg = lambda rs: round(sum(r["point_loss"] for r in rs) / len(rs), 2) if rs else None  # noqa: E731
        game_rows.append({
            "game_id": g["game_id"], "date": g["date"], "board_size": g["board_size"],
            "filename": g["source"]["filename"], "my_color": g["me"]["color"],
            "my_rank": g["me"]["rank"], "opponent": g["players"]["W" if g["me"]["color"] == "B" else "B"]["name"],
            "handicap": g["handicap"], "result": g["result"], "moves": len(g["moves"]),
            "my_avg_loss": avg(mine), "opp_avg_loss": avg(opp),
            "final_lead_for_me": rows[-1]["lead_after"] * (1 if rows[-1]["is_me"] else -1) if rows else None,
        })
    out = d / "derived"
    out.mkdir(parents=True, exist_ok=True)
    with (out / "moves.jsonl").open("w") as f:
        for r in rows_all:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with (out / "games.jsonl").open("w") as f:
        for r in game_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"Derived {len(rows_all)} move rows across {len(game_rows)} games")


def cmd_game(cfg, queries: list[str], latest: int | None, every: bool, notes: bool, perspective: str | None = None) -> None:
    from .game_report import run_game_reports

    games = load_games(cfg)
    if every:
        sel = games
    elif queries:
        sel = [g for g in games if any(q == g["game_id"] or q.lower() in g["source"]["filename"].lower() for q in queries)]
    else:
        pool = games
        if perspective:   # most recent games with that player
            pool = [g for g in games if any((g["players"][c]["name"] or "").lower() == perspective.lower() for c in "BW")]
        sel = pool[-(latest or 1):]
    if not sel:
        print("No game matches.")
        return
    if notes and not perspective:   # group safety needs KataGo playouts; computed once per game, then cached
        from .safety import run_safety
        run_safety(cfg, ROOT, sel)
        from .sente import run_sente
        run_sente(cfg, ROOT, sel)
    print(f"Game reports for {len(sel)} game(s):")
    run_game_reports(cfg, ROOT, games, sel, notes, perspective)


def cmd_safety(cfg, queries: list[str], force: bool) -> None:
    from .safety import run_safety

    games = load_games(cfg)
    if queries:
        games = [g for g in games if any(q == g["game_id"] or q.lower() in g["source"]["filename"].lower() for q in queries)]
    run_safety(cfg, ROOT, games, force)


def cmd_sente(cfg, queries: list[str], force: bool) -> None:
    from .sente import run_sente

    games = load_games(cfg)
    if queries:
        games = [g for g in games if any(q == g["game_id"] or q.lower() in g["source"]["filename"].lower() for q in queries)]
    run_sente(cfg, ROOT, games, force)


def cmd_review(cfg, sgf_path: str, side: str | None, notes: bool) -> None:
    """Review a shared game for both players (or one side): no aliases needed, ranks estimated when missing."""
    from .ingest import MIN_MOVES_SHARED, load_side
    from .katago import Engine
    from .strength import estimate

    path = Path(sgf_path).expanduser()
    colors = [side.upper()] if side else ["B", "W"]
    sides = [load_side(path, c) for c in colors]
    if len(sides[0]["moves"]) < MIN_MOVES_SHARED:
        print(f"Only {len(sides[0]['moves'])} moves; games under {MIN_MOVES_SHARED} moves are not reviewed.")
        return
    k = cfg["katago"]
    human = (ROOT / k["human_model"]) if k.get("human_model") else None
    missing = [g for g in sides if not g["me"]["rank"]]
    if missing and human and human.exists():
        engine = Engine(k["binary"], Path(k["config"]), Path(k["model"]), 1, human)
        try:
            for g in missing:
                est = estimate(engine, g, g["me"]["color"], k["rules"])
                if est:
                    g["me"].update(rank=est["rank"], rank_source="estimated", rank_label=est["label"],
                                   rank_scores=est["scores"])
        finally:
            engine.close()
    default = cfg.get("player", {}).get("default_rank", "20k")
    for g in sides:
        if not g["me"]["rank"]:
            g["me"].update(rank=default, rank_source="assumed")
        name = g["me"]["name"] or ("Black" if g["me"]["color"] == "B" else "White")
        how = {"sgf": "from the SGF", "estimated": f"estimated: {g['me'].get('rank_label')}",
               "assumed": "assumed"}[g["me"]["rank_source"]]
        print(f"  {name} ({g['me']['color']}): {g['me']['rank']} ({how})")
        write_json(data_dir(cfg) / "games" / f"{g['game_id']}.json", g)
    cmd_run(cfg, [g["game_id"] for g in sides], None, False, notes, False, None, [], False)


def cmd_run(cfg, queries: list[str], latest: int | None, every: bool, notes: bool, plan: bool,
            until: str | None, redo: list[str], force: bool) -> None:
    from .pipeline import ALIASES, LLM_STEPS, STEPS, Ctx, goreport_steps, run_pipeline

    games = load_games(cfg)
    if every:
        sel = games
    elif queries:
        sel = [g for g in games if any(q == g["game_id"] or q.lower() in g["source"]["filename"].lower() for q in queries)]
    else:
        sel = games[-(latest or 1):]
    if not sel:
        print("No game matches.")
        return
    redo = [n for s in redo for n in ALIASES.get(s, [s])]
    until = ALIASES[until][-1] if until in ALIASES else until
    bad = [s for s in redo + ([until] if until else []) if s not in STEPS]
    if bad:
        print(f"Unknown step(s): {', '.join(bad)}. Steps: {', '.join(STEPS)}")
        return
    ctx = Ctx(cfg, ROOT, games, write_notes=notes)
    steps = [st for st in goreport_steps() if notes or st.name not in LLM_STEPS]
    if until and until not in [st.name for st in steps]:
        print(f"--until {until} can't be used with --no-notes.")
        return
    done = run_pipeline(ctx, steps, sel, until, set(STEPS) if force else set(redo), plan)
    adopted = sum(1 for d in done if d[2] == "adopted existing output")
    work = [d for d in done if d[2] != "adopted existing output"]
    if adopted:
        print(f"{'Would adopt' if plan else 'Adopted'} {adopted} existing output(s) without rerunning them.")
    if plan:
        print(f"Plan for {len(sel)} game(s): {len(work)} step run(s) to do." if work else "Everything is up to date.")
    elif not work:
        print("Everything is up to date.")


def cmd_report(cfg) -> None:
    from .report import build_report

    path = build_report(cfg, ROOT, load_games(cfg))
    print(f"Report written to {path}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="goreport")
    ap.add_argument("command", choices=["ingest", "analyze", "derive", "deep", "patterns", "safety", "sente", "coach", "report", "game", "review",
                                        "run", "all"])
    ap.add_argument("games", nargs="*", help="game: game ids or parts of filenames")
    ap.add_argument("--latest", type=int, help="game: your N most recent games (default 1)")
    ap.add_argument("--all", dest="every", action="store_true", help="game: every game")
    ap.add_argument("--as", dest="perspective", help="game: report from this player's side (e.g. your opponent)")
    ap.add_argument("--no-notes", "--no-write", dest="no_notes", action="store_true",
                    help="game: don't ask Claude for new explanations")
    ap.add_argument("--force", action="store_true", help="re-analyse games already analysed")
    ap.add_argument("--side", choices=["B", "W", "b", "w"], help="review: only this player's side")
    ap.add_argument("--only", help="analyse only games whose filename contains this text")
    ap.add_argument("--plan", action="store_true", help="run: show which steps would run and why, run nothing")
    ap.add_argument("--until", help="run: stop after this step (e.g. sente: engine work only, no LLM)")
    ap.add_argument("--redo", action="append", default=[], help="run: redo this step even if up to date (repeatable)")
    a = ap.parse_args(argv)
    cfg = load_config()
    if a.command in ("ingest", "all"):
        cmd_ingest(cfg)
    if a.command in ("analyze", "all"):
        cmd_analyze(cfg, a.force, a.only)
    if a.command in ("derive", "all"):
        cmd_derive(cfg)
    if a.command in ("deep", "all"):
        cmd_deep(cfg)
    if a.command in ("patterns", "all"):
        cmd_patterns(cfg)
    if a.command == "safety":
        cmd_safety(cfg, a.games, a.force)
    if a.command == "sente":
        cmd_sente(cfg, a.games, a.force)
    if a.command in ("coach", "all"):
        cmd_coach(cfg)
    if a.command in ("report", "all"):
        cmd_report(cfg)
    if a.command == "game":
        cmd_game(cfg, a.games, a.latest, a.every, not a.no_notes, a.perspective)
    if a.command == "review":
        if len(a.games) != 1:
            ap.error("review takes exactly one SGF file")
        cmd_review(cfg, a.games[0], a.side, not a.no_notes)
    if a.command == "run":
        cmd_run(cfg, a.games, a.latest, a.every, not a.no_notes, a.plan, a.until, a.redo, a.force)


if __name__ == "__main__":
    main(sys.argv[1:])
