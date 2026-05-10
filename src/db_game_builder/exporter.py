from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from db_game_builder.config import CatalogConfig, load_config


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _split_languages(value: str | None) -> list[str]:
    if not value:
        return []
    parts = [p.strip() for p in value.replace(";", ",").split(",")]
    return [p.lower() for p in parts if p]


def _next_version(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COALESCE(MAX(version), 0) FROM export_manifest").fetchone()
    return int(row[0]) + 1


def build_snapshot(
    conn: sqlite3.Connection,
    config: CatalogConfig | None = None,
    *,
    version: int | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    cfg = config or load_config()
    ver = version if version is not None else _next_version(conn)
    ts = generated_at or _utcnow_iso()

    games_q = conn.execute("SELECT * FROM games ORDER BY serial")
    names_q = conn.execute("SELECT serial, lang, name FROM game_names")

    names_by_serial: dict[str, dict[str, str]] = {}
    for row in names_q:
        names_by_serial.setdefault(row["serial"], {})[row["lang"]] = row["name"]

    include = set(cfg.export.include_names)

    games_obj: dict[str, dict[str, Any]] = {}
    for row in games_q:
        entry: dict[str, Any] = {
            "name": row["name"],
            "publisher": row["publisher"],
            "region": row["region"],
            "languages": _split_languages(row["languages"]),
            "platform": row["platform"],
        }
        if row["title_id"]:
            entry["title_id"] = row["title_id"]
        if row["firmware"]:
            entry["firmware"] = row["firmware"]
        if row["image_size"] is not None:
            entry["image_size"] = row["image_size"]
        if row["release_name"]:
            entry["release_name"] = row["release_name"]
        if row["trimed_size"] is not None:
            entry["trimed_size"] = row["trimed_size"]
        if row["card_type"]:
            entry["card_type"] = row["card_type"]
        if row["group_name"]:
            entry["group_name"] = row["group_name"]

        names = names_by_serial.get(row["serial"])
        if names:
            filtered = {k: v for k, v in names.items() if not include or k in include}
            if filtered:
                entry["names"] = filtered

        games_obj[row["serial"]] = entry

    snapshot = {
        "version": ver,
        "generated_at": ts,
        "count": len(games_obj),
        "games": games_obj,
    }
    return snapshot


def write_snapshot(
    conn: sqlite3.Connection,
    config: CatalogConfig | None = None,
    *,
    output_dir: Path | str | None = None,
) -> tuple[Path, Path]:
    cfg = config or load_config()
    out_dir = Path(output_dir) if output_dir is not None else Path(cfg.export.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    snapshot = build_snapshot(conn, cfg)
    snapshot_path = out_dir / "games.json"
    version_path = out_dir / "version.json"

    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True))
    version_path.write_text(
        json.dumps(
            {
                "version": snapshot["version"],
                "generated_at": snapshot["generated_at"],
                "count": snapshot["count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )

    conn.execute(
        "INSERT OR REPLACE INTO export_manifest (version, generated_at, game_count) "
        "VALUES (?, ?, ?)",
        (snapshot["version"], snapshot["generated_at"], snapshot["count"]),
    )
    conn.commit()
    return snapshot_path, version_path
