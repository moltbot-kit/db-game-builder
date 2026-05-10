from __future__ import annotations

import sqlite3
import sys
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict
from pathlib import Path
from typing import Iterable, Iterator

from db_game_builder.config import CatalogConfig, SourceConfig, load_config
from db_game_builder.models import Release


# Field mappings: source XML element name -> Release attribute.
# Both nswdb (Switch) and 3dsdb (3DS) use lowercase element names with these
# common columns; 3dsdb omits firmware/card_type, nswdb omits title_id sometimes.
_XML_TO_FIELD: dict[str, str] = {
    "serial": "serial",
    "name": "name",
    "publisher": "publisher",
    "region": "region",
    "languages": "languages",
    "titleid": "title_id",
    "title_id": "title_id",
    "firmware": "firmware",
    "imagesize": "image_size",
    "image_size": "image_size",
    "releasename": "release_name",
    "release_name": "release_name",
    "trimmedsize": "trimed_size",
    "trimed_size": "trimed_size",
    "trimmed_size": "trimed_size",
    "cardtype": "card_type",
    "card_type": "card_type",
    "group": "group_name",
    "group_name": "group_name",
}

_INT_FIELDS = {"image_size", "trimed_size"}


class FetchError(RuntimeError):
    pass


def fetch_url(url: str, timeout: float = 30.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "db-game-builder/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except Exception as exc:  # pragma: no cover - network failure surface
        raise FetchError(f"failed to fetch {url}: {exc}") from exc


def parse_xml(data: bytes, *, source: str, platform: str) -> list[Release]:
    """Parse a release-list XML blob into Release objects.

    Accepts either `<releases><release>...</release></releases>` (nswdb / 3dsdb)
    or the bare list of `<release>` entries.
    """
    text = data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data
    root = ET.fromstring(text)
    entries = root.findall(".//release") if root.tag != "release" else [root]
    out: list[Release] = []
    for elem in entries:
        rec = _element_to_release(elem, source=source, platform=platform)
        if rec is not None:
            out.append(rec)
    return out


def _parse_tabular(text: str | bytes, *, source: str, platform: str) -> list[Release]:
    """Parse a `CODE = NAME` tabular release list (e.g. gametdb dstdb.txt).

    Skips the leading `TITLES = ...` header line and blank lines.
    """
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    out: list[Release] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("TITLES"):
            continue
        code, sep, name = line.partition("=")
        if not sep:
            continue
        code = code.strip()
        name = name.strip()
        if not code:
            continue
        out.append(Release(serial=code, platform=platform, source=source, name=name or None))
    print(f"parsed {source}: {len(out)} entries (tabular)", file=sys.stderr)
    return out


def _element_to_release(elem: ET.Element, *, source: str, platform: str) -> Release | None:
    fields: dict[str, str | int | None] = {}
    for child in elem:
        tag = child.tag.lower()
        attr = _XML_TO_FIELD.get(tag)
        if attr is None:
            continue
        value = (child.text or "").strip() or None
        if value is not None and attr in _INT_FIELDS:
            try:
                value = int(value)
            except ValueError:
                value = None
        fields[attr] = value

    serial = fields.get("serial")
    if not serial:
        return None
    return Release(
        serial=str(serial),
        platform=platform,
        source=source,
        name=fields.get("name"),  # type: ignore[arg-type]
        publisher=fields.get("publisher"),  # type: ignore[arg-type]
        region=fields.get("region"),  # type: ignore[arg-type]
        languages=fields.get("languages"),  # type: ignore[arg-type]
        title_id=fields.get("title_id"),  # type: ignore[arg-type]
        firmware=fields.get("firmware"),  # type: ignore[arg-type]
        image_size=fields.get("image_size"),  # type: ignore[arg-type]
        release_name=fields.get("release_name"),  # type: ignore[arg-type]
        trimed_size=fields.get("trimed_size"),  # type: ignore[arg-type]
        card_type=fields.get("card_type"),  # type: ignore[arg-type]
        group_name=fields.get("group_name"),  # type: ignore[arg-type]
    )


def write_releases(conn: sqlite3.Connection, releases: Iterable[Release]) -> int:
    """Upsert raw releases by (serial, source). Returns row count written."""
    sql = """
    INSERT INTO raw_releases
        (serial, name, publisher, region, languages, platform, title_id,
         firmware, image_size, release_name, trimed_size, card_type,
         group_name, source, fetched_at)
    VALUES (:serial, :name, :publisher, :region, :languages, :platform,
            :title_id, :firmware, :image_size, :release_name, :trimed_size,
            :card_type, :group_name, :source, datetime('now'))
    ON CONFLICT(serial, source) DO UPDATE SET
        name = excluded.name,
        publisher = excluded.publisher,
        region = excluded.region,
        languages = excluded.languages,
        platform = excluded.platform,
        title_id = excluded.title_id,
        firmware = excluded.firmware,
        image_size = excluded.image_size,
        release_name = excluded.release_name,
        trimed_size = excluded.trimed_size,
        card_type = excluded.card_type,
        group_name = excluded.group_name,
        fetched_at = datetime('now')
    """
    rows = [asdict(r) for r in releases]
    if not rows:
        return 0
    conn.executemany(sql, rows)
    conn.commit()
    return len(rows)


def fetch_source(
    conn: sqlite3.Connection,
    source: SourceConfig,
    *,
    fetch=None,
) -> int:
    """Fetch a single source, parse, and stage rows. Returns row count."""
    if not source.url or not source.platform:
        raise FetchError(f"source {source.name!r} is not fetchable")
    fn = fetch if fetch is not None else fetch_url
    data = fn(source.url)
    text = data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data
    first_line = text.lstrip().split("\n", 1)[0].strip()
    if first_line.startswith("TITLES"):
        releases = _parse_tabular(text, source=source.name, platform=source.platform)
    else:
        releases = parse_xml(data, source=source.name, platform=source.platform)
    return write_releases(conn, releases)


def fetch_all(
    conn: sqlite3.Connection,
    config: CatalogConfig | None = None,
    *,
    fetch=None,
) -> dict[str, int]:
    cfg = config or load_config()
    counts: dict[str, int] = {}
    for src in cfg.fetchable_sources():
        counts[src.name] = fetch_source(conn, src, fetch=fetch)
    return counts


def iter_xml_files(paths: Iterable[Path]) -> Iterator[tuple[Path, bytes]]:
    for p in paths:
        yield p, p.read_bytes()
