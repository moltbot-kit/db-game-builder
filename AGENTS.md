# db-game-builder — agent guide

A Python CLI that fetches game databases from `nswdb.com` (Switch) and
`3dsdb.com` (3DS), merges them by priority, and exports a single
serial-keyed JSON snapshot consumed by the VGSeller app.

## Stack

- Python 3.10+, **stdlib only** for runtime (`sqlite3`, `urllib.request`,
  `xml.etree.ElementTree`, `tomllib`).
- `pytest` is the only dev dependency.
- SQLite database (`game-builder.sqlite3` by default) is the source of truth.

## Layout

```
src/db_game_builder/
  cli.py          # argparse entry; dispatches subcommands
  config.py       # game-catalog.toml loader
  db.py           # connect + schema bootstrap
  models.py       # Release, GameEntry dataclasses
  fetcher.py      # HTTP + XML → raw_releases
  merger.py       # raw_releases → games (priority-based upsert)
  exporter.py     # games + game_names → dist/games.json + version.json
scripts/enrich-names.py
tests/
```

## Priority model

Lower number wins. Defaults from `game-catalog.toml` `[priorities]`:

| origin        | priority |
|---------------|---------:|
| `manual`      |        0 |
| `manual_edit` |       10 |
| `fetch`       |       50 |
| `import`      |       70 |

`merger.merge_source` runs an `INSERT … ON CONFLICT(serial) DO UPDATE`
where each column is `CASE WHEN excluded.priority <= games.priority THEN excluded.x ELSE games.x END`.
The same predicate guards `priority` and `origin`, so a manual entry is
sticky against subsequent fetches until a lower-priority write arrives.

## Workflow

```bash
python -m db_game_builder fetch              # XML → raw_releases (per source)
python -m db_game_builder merge              # raw_releases → games
python -m db_game_builder add <serial> --platform switch --name "..." [...]
python -m db_game_builder edit <serial> --name "..."
python -m db_game_builder lookup <serial>    # JSON dump of a single row
python -m db_game_builder export             # → dist/games.json + version.json
python -m db_game_builder build [--release]  # fetch + merge + export (+ gh release)
python -m db_game_builder status             # JSON stats
python -m db_game_builder enrich-names       # stub; see scripts/enrich-names.py
```

`build --release` requires the GitHub `gh` CLI and uploads the two
artifacts to the rolling `v1-latest` release with `--clobber`.

## Schema

Two real tables plus a manifest plus an aux name table:

- `games` — flat row, `serial` PK, platform-specific columns nullable.
- `raw_releases` — per-source staging, `UNIQUE(serial, source)`.
- `export_manifest` — version, generated_at, count.
- `game_names` — optional `(serial, lang) → name` for multi-language enrichment.

See `db.py:SCHEMA` for the exact DDL.

## Tests

```
pytest tests/ -v
```

`tests/test_fetcher.py`  — XML parsing + `raw_releases` upsert.
`tests/test_merger.py`   — priority precedence (manual beats fetch, edit sticks).
`tests/test_exporter.py` — snapshot shape, name filtering, version increment.
`tests/test_cli.py`      — CLI round-trips with an injected fetch.

The CLI tests monkeypatch `fetcher.fetch_url`; `fetch_all` resolves it at
call time (do not bind it as a default kwarg or the patch silently no-ops).

## Adding a source

1. Append a `[sources.<name>]` block to `game-catalog.toml` with
   `url`, `platform`, and `default_priority`.
2. If the XML uses non-standard tag names, extend `_XML_TO_FIELD` in
   `fetcher.py`.
3. The merge step picks up new sources automatically (by `DISTINCT source`
   in `raw_releases`); priority comes from the catalog.

## Multi-language names

`scripts/enrich-names.py` is a stub. To wire a real source, write rows
to `game_names(serial, lang, name)` — the exporter joins them and
filters by `[export].include_names`.
