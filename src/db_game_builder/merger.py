from __future__ import annotations

import sqlite3
from typing import Any

from db_game_builder.config import CatalogConfig, load_config


# Columns that the merge propagates from raw_releases to games (excluding
# bookkeeping columns priority/origin which are computed below).
_MERGE_FIELDS: tuple[str, ...] = (
    "name",
    "publisher",
    "region",
    "languages",
    "platform",
    "title_id",
    "firmware",
    "image_size",
    "release_name",
    "trimed_size",
    "card_type",
    "group_name",
)


def _case_field(field: str) -> str:
    """Per-field CASE expression: overwrite only if incoming priority wins."""
    return (
        f"{field} = CASE "
        f"WHEN excluded.priority <= games.priority "
        f"THEN excluded.{field} ELSE games.{field} END"
    )


def _build_upsert_sql() -> str:
    set_clauses = [_case_field(f) for f in _MERGE_FIELDS]
    set_clauses.append(
        "priority = CASE WHEN excluded.priority <= games.priority "
        "THEN excluded.priority ELSE games.priority END"
    )
    set_clauses.append(
        "origin = CASE WHEN excluded.priority <= games.priority "
        "THEN excluded.origin ELSE games.origin END"
    )
    set_clauses.append("updated_at = datetime('now')")
    return (
        "INSERT INTO games "
        "(serial, name, publisher, region, languages, platform, title_id, "
        "firmware, image_size, release_name, trimed_size, card_type, "
        "group_name, priority, origin) "
        "SELECT serial, name, publisher, region, languages, platform, "
        "title_id, firmware, image_size, release_name, trimed_size, "
        "card_type, group_name, :priority AS priority, :origin AS origin "
        "FROM raw_releases WHERE source = :source "
        "ON CONFLICT(serial) DO UPDATE SET " + ", ".join(set_clauses)
    )


_UPSERT_SQL = _build_upsert_sql()


def merge_source(
    conn: sqlite3.Connection,
    source: str,
    *,
    priority: int,
) -> int:
    """Merge all rows from raw_releases for a given source into games."""
    cur = conn.execute(
        _UPSERT_SQL, {"priority": priority, "origin": source, "source": source}
    )
    conn.commit()
    return cur.rowcount


def merge_all(
    conn: sqlite3.Connection,
    config: CatalogConfig | None = None,
) -> dict[str, int]:
    cfg = config or load_config()
    counts: dict[str, int] = {}
    # Walk distinct sources actually present in raw_releases so manual imports
    # via raw_releases also work; priority comes from the catalog if known.
    sources = [r[0] for r in conn.execute("SELECT DISTINCT source FROM raw_releases")]
    for name in sources:
        prio = cfg.sources[name].default_priority if name in cfg.sources else cfg.priorities.get("fetch", 50)
        counts[name] = merge_source(conn, name, priority=prio)
    return counts


# ---- Manual entry helpers ---------------------------------------------------


_GAME_COLUMNS: tuple[str, ...] = (
    "serial",
    "name",
    "publisher",
    "region",
    "languages",
    "platform",
    "title_id",
    "firmware",
    "image_size",
    "release_name",
    "trimed_size",
    "card_type",
    "group_name",
    "priority",
    "origin",
)


def upsert_manual(
    conn: sqlite3.Connection,
    serial: str,
    fields: dict[str, Any],
    *,
    priority: int = 0,
    origin: str = "manual",
) -> None:
    """Insert or replace a manual entry. Manual rows always override (lowest priority)."""
    payload = {k: None for k in _GAME_COLUMNS}
    payload.update(fields)
    payload["serial"] = serial
    payload["priority"] = priority
    payload["origin"] = origin
    if not payload.get("platform"):
        raise ValueError("platform is required for manual entries")

    columns = ", ".join(_GAME_COLUMNS)
    placeholders = ", ".join(f":{c}" for c in _GAME_COLUMNS)
    set_clauses = ", ".join(
        f"{c} = excluded.{c}" for c in _GAME_COLUMNS if c != "serial"
    )
    sql = (
        f"INSERT INTO games ({columns}) VALUES ({placeholders}) "
        f"ON CONFLICT(serial) DO UPDATE SET {set_clauses}, updated_at = datetime('now')"
    )
    conn.execute(sql, payload)
    conn.commit()


def edit_game(
    conn: sqlite3.Connection,
    serial: str,
    fields: dict[str, Any],
    *,
    priority: int = 10,
    origin: str = "manual_edit",
) -> bool:
    """Update specific columns on a game and bump priority. Returns True if updated."""
    if not fields:
        return False
    allowed = {c for c in _GAME_COLUMNS if c not in ("serial",)}
    bad = set(fields) - allowed
    if bad:
        raise ValueError(f"unknown columns: {sorted(bad)}")
    assignments = ", ".join(f"{k} = :{k}" for k in fields)
    params = dict(fields)
    params["serial"] = serial
    params["__priority"] = priority
    params["__origin"] = origin
    sql = (
        f"UPDATE games SET {assignments}, "
        "priority = :__priority, origin = :__origin, "
        "updated_at = datetime('now') WHERE serial = :serial"
    )
    cur = conn.execute(sql, params)
    conn.commit()
    return cur.rowcount > 0


def lookup(conn: sqlite3.Connection, serial: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM games WHERE serial = ?", (serial,)).fetchone()
    return dict(row) if row else None


def stats(conn: sqlite3.Connection) -> dict[str, Any]:
    games = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
    raw = conn.execute("SELECT COUNT(*) FROM raw_releases").fetchone()[0]
    by_platform = dict(
        conn.execute("SELECT platform, COUNT(*) FROM games GROUP BY platform").fetchall()
    )
    by_origin = dict(
        conn.execute("SELECT origin, COUNT(*) FROM games GROUP BY origin").fetchall()
    )
    return {
        "games": games,
        "raw_releases": raw,
        "by_platform": by_platform,
        "by_origin": by_origin,
    }
