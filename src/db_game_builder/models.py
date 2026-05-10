from __future__ import annotations

from dataclasses import dataclass, asdict, field, fields
from typing import Any


GAME_FIELDS: tuple[str, ...] = (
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
)


@dataclass
class Release:
    """A row staged from a source fetch (raw_releases)."""

    serial: str
    platform: str
    source: str
    name: str | None = None
    publisher: str | None = None
    region: str | None = None
    languages: str | None = None
    title_id: str | None = None
    firmware: str | None = None
    image_size: int | None = None
    release_name: str | None = None
    trimed_size: int | None = None
    card_type: str | None = None
    group_name: str | None = None

    def as_row(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GameEntry:
    """The merged source-of-truth row in `games`."""

    serial: str
    platform: str
    name: str | None = None
    publisher: str | None = None
    region: str | None = None
    languages: str | None = None
    title_id: str | None = None
    firmware: str | None = None
    image_size: int | None = None
    release_name: str | None = None
    trimed_size: int | None = None
    card_type: str | None = None
    group_name: str | None = None
    priority: int = 50
    origin: str = "nswdb"

    def as_row(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def field_names(cls) -> tuple[str, ...]:
        return tuple(f.name for f in fields(cls))
