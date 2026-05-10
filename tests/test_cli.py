import json

from db_game_builder import cli


SAMPLE_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<releases>
  <release>
    <serial>LA-H-AQ22A</serial>
    <name>Super Mario Odyssey</name>
    <publisher>Nintendo</publisher>
    <region>EUR</region>
    <languages>EN,FR</languages>
    <titleid>0100000000010000</titleid>
    <imagesize>14515</imagesize>
    <cardtype>gamecard</cardtype>
  </release>
</releases>
"""


def _common_args(tmp_path):
    # Point at a non-existent config so load_config() falls back to defaults.
    return ["--db", str(tmp_path / "g.sqlite3"), "--config", str(tmp_path / "no.toml")]


def test_add_lookup_export_round_trip(tmp_path, capsys):
    out_dir = tmp_path / "dist"
    base = _common_args(tmp_path)

    rc = cli.main(
        base
        + [
            "add",
            "X1",
            "--name",
            "Manual Game",
            "--publisher",
            "Me",
            "--region",
            "EUR",
            "--platform",
            "switch",
            "--languages",
            "EN,FR",
        ]
    )
    assert rc == 0
    capsys.readouterr()

    rc = cli.main(base + ["lookup", "X1"])
    assert rc == 0
    captured = capsys.readouterr().out
    payload = json.loads(captured)
    assert payload["name"] == "Manual Game"
    assert payload["platform"] == "switch"
    assert payload["priority"] == 0
    assert payload["origin"] == "manual"

    rc = cli.main(base + ["export", "--output-dir", str(out_dir)])
    assert rc == 0
    snap = json.loads((out_dir / "games.json").read_text())
    assert snap["count"] == 1
    assert "X1" in snap["games"]


def test_edit_bumps_priority(tmp_path, capsys):
    base = _common_args(tmp_path)
    cli.main(base + ["add", "X1", "--name", "A", "--platform", "switch"])
    capsys.readouterr()

    rc = cli.main(base + ["edit", "X1", "--name", "B"])
    assert rc == 0
    capsys.readouterr()

    cli.main(base + ["lookup", "X1"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["name"] == "B"
    assert payload["priority"] == 10
    assert payload["origin"] == "manual_edit"


def test_lookup_missing_returns_nonzero(tmp_path, capsys):
    rc = cli.main(_common_args(tmp_path) + ["lookup", "DOES-NOT-EXIST"])
    assert rc == 1


def test_fetch_and_merge_with_injected_fetch(tmp_path, monkeypatch, capsys):
    # Patch fetch_url at the module the CLI calls into.
    from db_game_builder import fetcher

    monkeypatch.setattr(fetcher, "fetch_url", lambda url, timeout=30.0: SAMPLE_XML)

    base = _common_args(tmp_path)
    rc = cli.main(base + ["fetch"])
    assert rc == 0
    capsys.readouterr()

    rc = cli.main(base + ["merge"])
    assert rc == 0
    capsys.readouterr()

    cli.main(base + ["lookup", "LA-H-AQ22A"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["name"] == "Super Mario Odyssey"
    assert payload["platform"] == "switch"


def test_status_prints_json(tmp_path, capsys):
    base = _common_args(tmp_path)
    cli.main(base + ["add", "X1", "--name", "A", "--platform", "switch"])
    capsys.readouterr()

    rc = cli.main(base + ["status"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["games"] == 1
    assert payload["by_platform"] == {"switch": 1}
