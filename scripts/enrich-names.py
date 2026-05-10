#!/usr/bin/env python3
"""Multi-language name enrichment.

For v1 this is a stub — wire up a real name source (PokeAPI for Pokémon games,
IGDB, or a curated mapping) and INSERT rows into ``game_names``::

    INSERT OR REPLACE INTO game_names (serial, lang, name) VALUES (?, ?, ?)

Usage::

    python scripts/enrich-names.py --db game-builder.sqlite3 [--source <name>]

The exporter automatically picks up ``game_names`` rows whose ``lang`` is in
``[export].include_names`` and emits them under each game's ``names`` field.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from db_game_builder.db import open_db  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Enrich games with multi-language names")
    parser.add_argument("--db", default="game-builder.sqlite3")
    parser.add_argument("--source", default="stub", help="name source identifier")
    args = parser.parse_args(argv)

    with open_db(args.db) as conn:
        rows = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
    print(f"enrich-names ({args.source}): {rows} games available; no enrichment performed (stub).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
