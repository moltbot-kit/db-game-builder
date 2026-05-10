from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Sequence

from db_game_builder import __version__
from db_game_builder.config import DEFAULT_CONFIG_PATH, load_config
from db_game_builder.db import DEFAULT_DB_PATH, open_db
from db_game_builder.exporter import write_snapshot
from db_game_builder.fetcher import fetch_all
from db_game_builder.merger import edit_game, lookup, merge_all, stats, upsert_manual


_EDITABLE_FIELDS: tuple[str, ...] = (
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


def _add_field_args(parser: argparse.ArgumentParser, *, required_platform: bool) -> None:
    for field in _EDITABLE_FIELDS:
        if field == "platform":
            parser.add_argument(
                "--platform",
                required=required_platform,
                help="platform key (e.g. switch, n3ds)",
            )
        elif field in ("image_size", "trimed_size"):
            parser.add_argument(f"--{field.replace('_', '-')}", type=int)
        else:
            parser.add_argument(f"--{field.replace('_', '-')}")


def _collect_fields(args: argparse.Namespace) -> dict[str, object]:
    out: dict[str, object] = {}
    for field in _EDITABLE_FIELDS:
        val = getattr(args, field, None)
        if val is not None:
            out[field] = val
    return out


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="db-game-builder",
        description="Fetch, merge, and export the unified game database.",
    )
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="path to SQLite DB")
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG_PATH),
        help="path to game-catalog.toml",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("fetch", help="download source XML into raw_releases")
    sub.add_parser("merge", help="upsert raw_releases into games using priority rules")

    p_add = sub.add_parser("add", help="add a manual entry (priority 0)")
    p_add.add_argument("serial")
    _add_field_args(p_add, required_platform=True)

    p_edit = sub.add_parser("edit", help="modify an entry; bumps priority to 10")
    p_edit.add_argument("serial")
    _add_field_args(p_edit, required_platform=False)

    p_lookup = sub.add_parser("lookup", help="print one game as JSON")
    p_lookup.add_argument("serial")

    p_export = sub.add_parser("export", help="write dist/games.json + version.json")
    p_export.add_argument("--output-dir", default=None)

    p_build = sub.add_parser("build", help="fetch + merge + export")
    p_build.add_argument("--release", action="store_true", help="attach output to GitHub release v1-latest")
    p_build.add_argument("--output-dir", default=None)

    sub.add_parser("status", help="print database statistics")

    sub.add_parser("enrich-names", help="enrich entries with multi-language names")

    return parser


def _cmd_fetch(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    with open_db(args.db) as conn:
        counts = fetch_all(conn, cfg)
    for src, n in counts.items():
        print(f"fetched {src}: {n} releases")
    if not counts:
        print("no fetchable sources configured")
    return 0


def _cmd_merge(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    with open_db(args.db) as conn:
        counts = merge_all(conn, cfg)
    for src, n in counts.items():
        print(f"merged {src}: {n} rows touched")
    if not counts:
        print("no raw_releases to merge")
    return 0


def _cmd_add(args: argparse.Namespace) -> int:
    fields = _collect_fields(args)
    cfg = load_config(args.config)
    prio = cfg.priorities.get("manual", 0)
    with open_db(args.db) as conn:
        upsert_manual(conn, args.serial, fields, priority=prio, origin="manual")
    print(f"added {args.serial} (priority={prio})")
    return 0


def _cmd_edit(args: argparse.Namespace) -> int:
    fields = _collect_fields(args)
    if not fields:
        print("no fields specified", file=sys.stderr)
        return 2
    cfg = load_config(args.config)
    prio = cfg.priorities.get("manual_edit", 10)
    with open_db(args.db) as conn:
        ok = edit_game(conn, args.serial, fields, priority=prio, origin="manual_edit")
    if not ok:
        print(f"no game with serial {args.serial}", file=sys.stderr)
        return 1
    print(f"edited {args.serial} (priority={prio})")
    return 0


def _cmd_lookup(args: argparse.Namespace) -> int:
    with open_db(args.db) as conn:
        row = lookup(conn, args.serial)
    if not row:
        print(f"not found: {args.serial}", file=sys.stderr)
        return 1
    print(json.dumps(row, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    with open_db(args.db) as conn:
        snapshot, version = write_snapshot(conn, cfg, output_dir=args.output_dir)
    print(f"wrote {snapshot}")
    print(f"wrote {version}")
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    with open_db(args.db) as conn:
        fetched = fetch_all(conn, cfg)
        for src, n in fetched.items():
            print(f"fetched {src}: {n}")
        merged = merge_all(conn, cfg)
        for src, n in merged.items():
            print(f"merged {src}: {n}")
        snapshot, version = write_snapshot(conn, cfg, output_dir=args.output_dir)
    print(f"wrote {snapshot}")
    print(f"wrote {version}")

    if args.release:
        return _attach_release(snapshot, version)
    return 0


def _attach_release(snapshot: Path, version: Path) -> int:
    if shutil.which("gh") is None:
        print("gh CLI not found; skipping release upload", file=sys.stderr)
        return 1
    tag = "v1-latest"
    title = "v1-latest"
    # Best-effort: create the release if missing, then clobber assets.
    subprocess.run(
        ["gh", "release", "view", tag],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        ["gh", "release", "create", tag, "--title", title, "--notes", "rolling latest snapshot"],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    rc = subprocess.run(
        ["gh", "release", "upload", tag, str(snapshot), str(version), "--clobber"],
        check=False,
    ).returncode
    if rc != 0:
        print("release upload failed", file=sys.stderr)
    return rc


def _cmd_status(args: argparse.Namespace) -> int:
    with open_db(args.db) as conn:
        s = stats(conn)
    print(json.dumps(s, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def _cmd_enrich(args: argparse.Namespace) -> int:
    print("enrich-names: stub for v1; use scripts/enrich-names.py once a name source is wired up")
    return 0


_DISPATCH = {
    "fetch": _cmd_fetch,
    "merge": _cmd_merge,
    "add": _cmd_add,
    "edit": _cmd_edit,
    "lookup": _cmd_lookup,
    "export": _cmd_export,
    "build": _cmd_build,
    "status": _cmd_status,
    "enrich-names": _cmd_enrich,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = _DISPATCH[args.command]
    return handler(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
