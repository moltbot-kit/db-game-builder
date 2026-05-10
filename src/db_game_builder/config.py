from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]


DEFAULT_CONFIG_PATH = Path("game-catalog.toml")


@dataclass(frozen=True)
class SourceConfig:
    name: str
    url: str | None
    platform: str | None
    default_priority: int


@dataclass(frozen=True)
class ExportConfig:
    output_dir: str = "dist"
    include_names: tuple[str, ...] = ("en",)


@dataclass(frozen=True)
class CatalogConfig:
    sources: dict[str, SourceConfig] = field(default_factory=dict)
    priorities: dict[str, int] = field(default_factory=dict)
    export: ExportConfig = field(default_factory=ExportConfig)

    def source(self, name: str) -> SourceConfig:
        if name not in self.sources:
            raise KeyError(f"unknown source: {name}")
        return self.sources[name]

    def fetchable_sources(self) -> list[SourceConfig]:
        return [s for s in self.sources.values() if s.url]


def load_config(path: Path | str = DEFAULT_CONFIG_PATH) -> CatalogConfig:
    p = Path(path)
    if not p.exists():
        return _default_config()
    with p.open("rb") as fh:
        raw: dict[str, Any] = tomllib.load(fh)
    return _parse(raw)


def _default_config() -> CatalogConfig:
    return CatalogConfig(
        sources={
            "nswdb": SourceConfig("nswdb", "https://nswdb.com/xml.php", "switch", 50),
            "3dsdb": SourceConfig("3dsdb", "https://3dsdb.com/xml.php", "n3ds", 50),
            "manual": SourceConfig("manual", None, None, 0),
        },
        priorities={"manual": 0, "manual_edit": 10, "fetch": 50, "import": 70},
        export=ExportConfig(),
    )


def _parse(raw: dict[str, Any]) -> CatalogConfig:
    sources_raw = raw.get("sources", {}) or {}
    sources: dict[str, SourceConfig] = {}
    for name, data in sources_raw.items():
        sources[name] = SourceConfig(
            name=name,
            url=data.get("url"),
            platform=data.get("platform"),
            default_priority=int(data.get("default_priority", 50)),
        )

    priorities = {k: int(v) for k, v in (raw.get("priorities", {}) or {}).items()}
    if not priorities:
        priorities = {"manual": 0, "manual_edit": 10, "fetch": 50, "import": 70}

    export_raw = raw.get("export", {}) or {}
    export = ExportConfig(
        output_dir=export_raw.get("output_dir", "dist"),
        include_names=tuple(export_raw.get("include_names", ["en"])),
    )

    return CatalogConfig(sources=sources, priorities=priorities, export=export)
