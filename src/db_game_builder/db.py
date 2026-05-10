from __future__ import annotations

import sqlite3
from pathlib import Path

DEFAULT_DB_PATH = Path("game-builder.sqlite3")

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    serial TEXT PRIMARY KEY,
    name TEXT,
    publisher TEXT,
    region TEXT,
    languages TEXT,
    platform TEXT NOT NULL,
    title_id TEXT,
    firmware TEXT,
    image_size INTEGER,
    release_name TEXT,
    trimed_size INTEGER,
    card_type TEXT,
    group_name TEXT,
    priority INTEGER DEFAULT 50,
    origin TEXT DEFAULT 'nswdb',
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS raw_releases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    serial TEXT NOT NULL,
    name TEXT,
    publisher TEXT,
    region TEXT,
    languages TEXT,
    platform TEXT NOT NULL,
    title_id TEXT,
    firmware TEXT,
    image_size INTEGER,
    release_name TEXT,
    trimed_size INTEGER,
    card_type TEXT,
    group_name TEXT,
    source TEXT NOT NULL,
    fetched_at TEXT DEFAULT (datetime('now')),
    UNIQUE(serial, source)
);

CREATE TABLE IF NOT EXISTS export_manifest (
    version INTEGER PRIMARY KEY,
    generated_at TEXT,
    game_count INTEGER
);

CREATE TABLE IF NOT EXISTS game_names (
    serial TEXT NOT NULL,
    lang TEXT NOT NULL,
    name TEXT NOT NULL,
    PRIMARY KEY (serial, lang),
    FOREIGN KEY (serial) REFERENCES games(serial) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_games_platform ON games(platform);
CREATE INDEX IF NOT EXISTS idx_raw_releases_source ON raw_releases(source);
"""


def connect(path: Path | str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def open_db(path: Path | str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = connect(path)
    init_schema(conn)
    return conn
