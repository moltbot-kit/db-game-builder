# db-game-builder

A zero-dependency Python CLI that fetches Switch / 3DS game databases,
merges them with priority rules, and emits a single serial-keyed JSON
snapshot for the VGSeller app.

See [AGENTS.md](AGENTS.md) for architecture and workflow.

## Quickstart

```bash
pip install -e ".[dev]"
python -m db_game_builder build         # fetch + merge + export
python -m db_game_builder lookup LA-H-AQ22A
pytest -v
```
