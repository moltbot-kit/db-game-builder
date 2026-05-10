from db_game_builder.config import CatalogConfig, ExportConfig, SourceConfig
from db_game_builder.db import open_db
from db_game_builder.fetcher import write_releases
from db_game_builder.merger import (
    edit_game,
    lookup,
    merge_all,
    merge_source,
    stats,
    upsert_manual,
)
from db_game_builder.models import Release


def _cfg() -> CatalogConfig:
    return CatalogConfig(
        sources={
            "nswdb": SourceConfig("nswdb", "https://x", "switch", 50),
            "manual": SourceConfig("manual", None, None, 0),
        },
        priorities={"manual": 0, "manual_edit": 10, "fetch": 50, "import": 70},
        export=ExportConfig(),
    )


def _release(**kw):
    base = dict(serial="LA-H-AQ22A", platform="switch", source="nswdb", name="Mario")
    base.update(kw)
    return Release(**base)


def test_merge_inserts_from_raw_releases(tmp_path):
    db = tmp_path / "g.sqlite3"
    with open_db(db) as conn:
        write_releases(conn, [_release()])
        n = merge_source(conn, "nswdb", priority=50)
        assert n == 1
        row = lookup(conn, "LA-H-AQ22A")
        assert row is not None
        assert row["name"] == "Mario"
        assert row["priority"] == 50
        assert row["origin"] == "nswdb"


def test_lower_priority_overrides_higher(tmp_path):
    db = tmp_path / "g.sqlite3"
    with open_db(db) as conn:
        # First, fetch row at priority 50.
        write_releases(conn, [_release(name="From Source")])
        merge_source(conn, "nswdb", priority=50)

        # Now upsert manual at priority 0 — should win.
        upsert_manual(
            conn,
            "LA-H-AQ22A",
            {"name": "Manual Override", "platform": "switch"},
            priority=0,
            origin="manual",
        )
        row = lookup(conn, "LA-H-AQ22A")
        assert row["name"] == "Manual Override"
        assert row["priority"] == 0
        assert row["origin"] == "manual"


def test_higher_priority_does_not_overwrite_lower(tmp_path):
    db = tmp_path / "g.sqlite3"
    with open_db(db) as conn:
        # Manual entry first (priority 0).
        upsert_manual(
            conn,
            "LA-H-AQ22A",
            {"name": "Manual Truth", "platform": "switch"},
            priority=0,
        )
        # Then a fetched row at priority 50 — must NOT overwrite the manual.
        write_releases(conn, [_release(name="Source Garbage")])
        merge_source(conn, "nswdb", priority=50)

        row = lookup(conn, "LA-H-AQ22A")
        assert row["name"] == "Manual Truth"
        assert row["priority"] == 0
        assert row["origin"] == "manual"


def test_edit_bumps_priority_to_manual_edit(tmp_path):
    db = tmp_path / "g.sqlite3"
    with open_db(db) as conn:
        write_releases(conn, [_release(name="Original")])
        merge_source(conn, "nswdb", priority=50)

        ok = edit_game(conn, "LA-H-AQ22A", {"name": "Edited"}, priority=10)
        assert ok is True
        row = lookup(conn, "LA-H-AQ22A")
        assert row["name"] == "Edited"
        assert row["priority"] == 10
        assert row["origin"] == "manual_edit"

        # A subsequent fetch at priority 50 must not clobber the edit.
        write_releases(conn, [_release(name="From Source Again")])
        merge_source(conn, "nswdb", priority=50)
        row = lookup(conn, "LA-H-AQ22A")
        assert row["name"] == "Edited"


def test_merge_all_uses_config_priorities(tmp_path):
    db = tmp_path / "g.sqlite3"
    with open_db(db) as conn:
        write_releases(conn, [_release()])
        counts = merge_all(conn, _cfg())
        assert counts == {"nswdb": 1}
        row = lookup(conn, "LA-H-AQ22A")
        assert row["priority"] == 50


def test_stats_returns_counts(tmp_path):
    db = tmp_path / "g.sqlite3"
    with open_db(db) as conn:
        upsert_manual(conn, "S1", {"name": "A", "platform": "switch"}, priority=0)
        upsert_manual(conn, "S2", {"name": "B", "platform": "n3ds"}, priority=0)
        s = stats(conn)
        assert s["games"] == 2
        assert s["by_platform"] == {"switch": 1, "n3ds": 1}
        assert s["by_origin"] == {"manual": 2}
