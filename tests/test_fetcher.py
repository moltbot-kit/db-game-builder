from db_game_builder.db import open_db
from db_game_builder.fetcher import parse_xml, write_releases


SAMPLE_NSWDB = b"""<?xml version="1.0" encoding="UTF-8"?>
<releases>
  <release>
    <serial>LA-H-AQ22A</serial>
    <name>Super Mario Odyssey</name>
    <publisher>Nintendo</publisher>
    <region>EUR</region>
    <languages>EN,FR,DE,ES,IT,NL</languages>
    <titleid>0100000000010000</titleid>
    <firmware>3.0.0</firmware>
    <imagesize>14515</imagesize>
    <releasename>Super.Mario.Odyssey.NSW-VENOM</releasename>
    <trimmedsize>5400</trimmedsize>
    <cardtype>gamecard</cardtype>
    <group>VENOM</group>
  </release>
  <release>
    <serial>HAC-0001</serial>
    <name>1-2 Switch</name>
    <publisher>Nintendo</publisher>
    <region>USA</region>
    <languages>EN</languages>
    <titleid>0100300000000000</titleid>
    <imagesize>2000</imagesize>
    <cardtype>gamecard</cardtype>
  </release>
</releases>
"""


def test_parse_xml_extracts_all_fields():
    rows = parse_xml(SAMPLE_NSWDB, source="nswdb", platform="switch")
    assert len(rows) == 2
    first = rows[0]
    assert first.serial == "LA-H-AQ22A"
    assert first.name == "Super Mario Odyssey"
    assert first.publisher == "Nintendo"
    assert first.title_id == "0100000000010000"
    assert first.image_size == 14515
    assert first.trimed_size == 5400
    assert first.card_type == "gamecard"
    assert first.group_name == "VENOM"
    assert first.platform == "switch"
    assert first.source == "nswdb"


def test_parse_xml_skips_entries_without_serial():
    xml = b"<releases><release><name>Nope</name></release></releases>"
    assert parse_xml(xml, source="nswdb", platform="switch") == []


def test_write_releases_upserts_by_serial_and_source(tmp_path):
    db = tmp_path / "g.sqlite3"
    with open_db(db) as conn:
        rows = parse_xml(SAMPLE_NSWDB, source="nswdb", platform="switch")
        n = write_releases(conn, rows)
        assert n == 2
        # Re-write same data — count of rows in raw_releases must remain 2.
        write_releases(conn, rows)
        count = conn.execute("SELECT COUNT(*) FROM raw_releases").fetchone()[0]
        assert count == 2


def test_write_releases_keeps_separate_rows_per_source(tmp_path):
    db = tmp_path / "g.sqlite3"
    with open_db(db) as conn:
        rows_a = parse_xml(SAMPLE_NSWDB, source="nswdb", platform="switch")
        rows_b = parse_xml(SAMPLE_NSWDB, source="other", platform="switch")
        write_releases(conn, rows_a)
        write_releases(conn, rows_b)
        count = conn.execute("SELECT COUNT(*) FROM raw_releases").fetchone()[0]
        assert count == 4
