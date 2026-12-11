# Review service

- Turns a shared Go game into a review: KataGo analysis, move labels, key moments, group safety, sente and gote, and short written notes.
- The engine is `goreport`, a step pipeline (analyze, derive, deep, patterns, safety, sente, notes, summary, themes, render).
- Not deployed yet. See `docs/review-service.md` for status and the plan.

## Local Development

- `python3.12 -m venv .venv`
- `.venv/bin/python -m pip install -r requirements-dev.txt`
- `.venv/bin/python -m pytest`
- Running the pipeline needs KataGo, its networks and a `config.toml` (copy `config.example.toml`).

## Licences

- Kifu-Sensei board engine and concept detectors (MIT) and KataGo's neural networks: see `THIRD_PARTY_NOTICES.md`.
