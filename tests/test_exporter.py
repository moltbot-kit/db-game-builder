import json

from db_game_builder.config import CatalogConfig, ExportConfig, SourceConfig
from db_game_builder.db import open_db
from db_game_builder.exporter import build_snapshot, write_snapshot
from db_game_builder.merger import upsert_manual


def _cfg(include=("en", "fr")):
    return CatalogConfig(
        sources={"manual": SourceConfig("manual", None, None, 0)},
        priorities={"manual": 0, "manual_edit": 10, "fetch": 50, "import": 70},
        export=ExportConfig(output_dir="dist", include_names=tuple(include)),
    )


def test_build_snapshot_shape(tmp_path):
    db = tmp_path / "g.sqlite3"
    with open_db(db) as conn:
        upsert_manual(
            conn,
            "LA-H-AQ22A",
            {
                "name": "Super Mario Odyssey",
                "publisher": "Nintendo",
                "region": "EUR",
                "languages": "EN,FR,DE,ES,IT,NL",
                "platform": "switch",
                "card_type": "gamecard",
            },
        )
        snap = build_snapshot(conn, _cfg())
    assert snap["version"] == 1
    assert snap["count"] == 1
    assert "LA-H-AQ22A" in snap["games"]
    g = snap["games"]["LA-H-AQ22A"]
    assert g["name"] == "Super Mario Odyssey"
    assert g["platform"] == "switch"
    assert g["card_type"] == "gamecard"
    assert g["languages"] == ["en", "fr", "de", "es", "it", "nl"]


def test_build_snapshot_includes_filtered_names(tmp_path):
    db = tmp_path / "g.sqlite3"
    with open_db(db) as conn:
        upsert_manual(conn, "X1", {"name": "Game", "platform": "switch"})
        conn.executemany(
            "INSERT INTO game_names(serial, lang, name) VALUES (?, ?, ?)",
            [("X1", "fr", "Jeu"), ("X1", "ja", "ゲーム")],
        )
        conn.commit()
        snap = build_snapshot(conn, _cfg(include=("en", "fr")))
    assert snap["games"]["X1"]["names"] == {"fr": "Jeu"}


def test_write_snapshot_emits_files_and_manifest(tmp_path):
    db = tmp_path / "g.sqlite3"
    out = tmp_path / "dist"
    with open_db(db) as conn:
        upsert_manual(conn, "X1", {"name": "Game", "platform": "switch"})
        snap_path, ver_path = write_snapshot(conn, _cfg(), output_dir=out)
        assert snap_path.exists() and ver_path.exists()

        snap = json.loads(snap_path.read_text())
        ver = json.loads(ver_path.read_text())
        assert snap["count"] == 1
        assert ver == {
            "version": snap["version"],
            "generated_at": snap["generated_at"],
            "count": 1,
        }
        manifest = [
            tuple(r)
            for r in conn.execute(
                "SELECT version, game_count FROM export_manifest"
            ).fetchall()
        ]
        assert manifest == [(snap["version"], 1)]


def test_write_snapshot_increments_version(tmp_path):
    db = tmp_path / "g.sqlite3"
    out = tmp_path / "dist"
    with open_db(db) as conn:
        upsert_manual(conn, "X1", {"name": "A", "platform": "switch"})
        write_snapshot(conn, _cfg(), output_dir=out)
        upsert_manual(conn, "X2", {"name": "B", "platform": "switch"})
        snap_path, _ = write_snapshot(conn, _cfg(), output_dir=out)
        snap = json.loads(snap_path.read_text())
        assert snap["version"] == 2
        assert snap["count"] == 2
