# Review service

- Turns a shared Go game into a review: KataGo analysis, move labels, key moments, group safety, sente and gote, and short written notes.
- The engine is `goreport`, a step pipeline (analyze, derive, deep, patterns, safety, sente, notes, summary, themes).
- The review comes out as small data files for the app, one per part (`goreport/review_parts.py`); the app draws the boards and charts.
- Not deployed yet. See `docs/review-service.md` for status and the plan.

## Local Development

- Python and the packages are managed with [uv](https://docs.astral.sh/uv/): `pyproject.toml` and `uv.lock`.
- `uv sync` (uv installs Python 3.14 itself, the same version as the detection service; a system or conda Python is never used)
- `uv run pytest`
- Running the pipeline needs KataGo, its networks and a `config.toml` (copy `config.example.toml`).

## Licences

- Kifu-Sensei board engine and concept detectors (MIT) and KataGo's neural networks: see `THIRD_PARTY_NOTICES.md`.
