# db-game-builder — Specification

> Multi-platform video game database builder with priority-based merging, manual entry support, and JSON export for the VGSeller app.

## 1. Purpose

A Python CLI tool that:

1. **Fetches** game databases from public XML sources (`nswdb.com`, `3dsdb.com`)
2. **Merges** them into a unified SQLite database with configurable priority rules
3. **Supports manual entries** — add, edit, correct fetched data without fear of overwrite
4. **Exports** a serial-keyed JSON snapshot consumed by the VGSeller Android app
5. **Distributes** the snapshot via GitHub Releases (`v1-latest` rolling tag)

## 2. Design Principles

### 2.1 Source of truth
The **SQLite database** (`game-builder.sqlite3`) is the canonical source. The JSON export is a derived artifact.

### 2.2 Priority-based merging
Every row has a `priority` (lower = higher authority). A fetch with priority 50 will **never overwrite** a manual entry at priority 0. See §4.

### 2.3 Zero runtime dependencies
`sqlite3`, `urllib.request`, `xml.etree.ElementTree`, `tomllib` — all Python stdlib.

### 2.4 Flat schema with nullable platform columns
One `games` table. Platform-specific columns (`title_id`, `firmware`, `image_size`) are NULL when not applicable. Adding a new platform (PS3, PS4) means adding columns via migration — no schema redesign.

### 2.5 Config-driven sources
Adding a new data source is a TOML block, not a code change. See §3.4.

## 3. Architecture

### 3.1 Data flow

```
nswdb.com/xml ──→ fetch ──→ raw_releases (staging)
3dsdb.com/xml ──→                       ↓
                                  merge (priority rules)
                                        ↓
manual add/edit ──────────────→    games table
                                        ↓
                                  export ──→ dist/games.json
                                            dist/version.json
                                              ↓
                                     GitHub Release v1-latest
                                              ↓
                                    VGSeller polls at startup
```

### 3.2 Table design

#### `games` — canonical source of truth

| Column | Type | Description |
|---|---|---|
| `serial` | TEXT PK | Product code (e.g. `LA-H-AQ22A`, `CTR-P-AAAP`) |
| `name` | TEXT | Display name |
| `publisher` | TEXT | Publisher name |
| `region` | TEXT | Region code (EUR, USA, JPN, ...) |
| `languages` | TEXT | Comma-separated language tags |
| `platform` | TEXT | `switch`, `n3ds`, `ds`, `ps3`, ... |
| `title_id` | TEXT | Nintendo Title ID (NULL for non-Nintendo) |
| `firmware` | TEXT | Required system firmware (NULL for non-Nintendo) |
| `image_size` | INTEGER | Game image size in bytes (NULL for non-Nintendo) |
| `release_name` | TEXT | Alternate release name |
| `trimed_size` | INTEGER | Trimmed ROM size |
| `card_type` | TEXT | Physical media type (`gamecard`, `bluray`, ...) |
| `group_name` | TEXT | Group/category |
| `priority` | INTEGER | Authority level (lower = higher trust) |
| `origin` | TEXT | Source identifier (`nswdb`, `3dsdb`, `manual`, `import`) |
| `created_at` | TEXT | ISO-8601 creation timestamp |
| `updated_at` | TEXT | ISO-8601 last modification timestamp |

#### `raw_releases` — staging for fetched data

Same columns as `games` plus:
- `id` INTEGER PK AUTOINCREMENT
- `source` TEXT — source name matching TOML key
- `fetched_at` TEXT — when this row was fetched
- `UNIQUE(serial, source)` — one row per serial per source

#### `game_names` — multi-language names

| Column | Type |
|---|---|
| `serial` | TEXT |
| `lang` | TEXT (ISO 639-1) |
| `name` | TEXT |
| PRIMARY KEY | `(serial, lang)` |

#### `export_manifest` — export history

| Column | Type |
|---|---|
| `version` | INTEGER PK |
| `generated_at` | TEXT |
| `game_count` | INTEGER |

### 3.3 Priority model

| Origin | Priority | Meaning |
|---|---|---|
| `manual` | 0 | User-created entry. **Never overwritten** by any fetch. |
| `manual_edit` | 10 | User edited a previously-fetched entry. Beats all fetches. |
| Fetch sources | 50 | Standard XML fetch (nswdb, 3dsdb, ...). |
| `import` | 70 | Bulk CSV import. Lowest trust. |

Configurable per source in `game-catalog.toml` `[priorities]` section.

### 3.4 Configuration (`game-catalog.toml`)

```toml
[sources.nswdb]
url = "https://nswdb.com/xml.php"
platform = "switch"
default_priority = 50

[sources.3dsdb]
url = "https://3dsdb.com/xml.php"
platform = "n3ds"
default_priority = 50

[priorities]
manual = 0
manual_edit = 10
fetch = 50
import = 70

[export]
output_dir = "dist"
include_names = ["en", "fr", "de", "es", "it"]
```

Adding a new source (e.g., PS3 database):
```toml
[sources.ps3db]
url = "https://ps3.example.com/xml.php"
platform = "ps3"
default_priority = 50
```

### 3.4 Merge logic

```sql
INSERT INTO games (...columns...)
SELECT ...columns... FROM raw_releases r
WHERE r.source = ? AND r.serial IS NOT NULL
ON CONFLICT(serial) DO UPDATE SET
    name = CASE WHEN excluded.priority <= games.priority
           THEN excluded.name ELSE games.name END,
    -- ... repeated for every column ...
    priority = CASE WHEN excluded.priority <= games.priority
              THEN excluded.priority ELSE games.priority END,
    origin = CASE WHEN excluded.priority <= games.priority
            THEN excluded.origin ELSE games.origin END,
    updated_at = datetime('now')
```

**Rule:** An incoming row overwrites a column **only if** `incoming.priority <= existing.priority`. The `priority` and `origin` columns themselves follow the same rule — if the incoming row doesn't have authority, the existing values are preserved.

### 3.5 JSON export format

```json
{
  "version": 42,
  "generated_at": "2026-05-10T12:00:00Z",
  "count": 5234,
  "games": {
    "LA-H-AQ22A": {
      "name": "Super Mario Odyssey",
      "publisher": "Nintendo",
      "region": "EUR",
      "languages": ["en", "fr", "de", "es", "it", "nl"],
      "platform": "switch",
      "card_type": "gamecard",
      "names": {
        "fr": "Super Mario Odyssey",
        "de": "Super Mario Odyssey"
      }
    }
  }
}
```

**Key:** `serial` (product code). **Value:** game data object.
`names` is populated from the `game_names` table, filtered by `[export].include_names`.

## 4. CLI Reference

All commands: `python -m db_game_builder <command> [options]`

### 4.1 `fetch`
Pull XML from all configured sources → `raw_releases`.

```
python -m db_game_builder fetch
python -m db_game_builder fetch --source nswdb    # single source
```

### 4.2 `merge`
Upsert `raw_releases` into `games` with priority rules.

```
python -m db_game_builder merge
python -m db_game_builder merge --source nswdb    # single source
```

### 4.3 `add`
Create a manual entry (priority 0).

```
python -m db_game_builder add "LA-H-AQ22A" \
  --platform switch \
  --name "Super Mario Odyssey" \
  --publisher Nintendo \
  --region EUR
```

### 4.4 `edit`
Modify an existing entry, bumping priority to 10.

```
python -m db_game_builder edit "LA-H-AQ22A" --name "Super Mario Odyssey (EUR)"
```

### 4.5 `lookup`
Query a single serial.

```
python -m db_game_builder lookup "LA-H-AQ22A"
# JSON output to stdout
```

### 4.6 `export`
Generate `dist/games.json` + `dist/version.json`.

```
python -m db_game_builder export
```

### 4.7 `build`
Full pipeline: `fetch → merge → export`. Optional `--release` uploads to GitHub.

```
python -m db_game_builder build
python -m db_game_builder build --release    # + gh release upload to v1-latest
```

### 4.8 `status`
Database statistics (JSON).

```
python -m db_game_builder status
```

### 4.9 `enrich-names`
Populate multi-language names in `game_names` table (stub for v1).

```
python -m db_game_builder enrich-names
```

## 5. VGSeller Integration

### 5.1 Bundled fallback
`game-catalog-snapshot.json` is bundled in `app/src/main/assets/` as an offline fallback — same pattern as `pokemon-card-snapshot.json`.

### 5.2 Startup refresh
At app startup:
1. HTTP GET latest GitHub Release metadata for `v1-latest` tag
2. Read `version.json` from the release assets
3. If `version > bundled_version`: download `games.json` → write to `context.filesDir`
4. Load into memory as `Map<String, GameEntry>` — O(1) serial lookup

### 5.3 Classification flow
1. Image classifier detects platform from cartridge shape → narrows serial regex search
2. OCR extracts product code via platform-specific regex patterns
3. Lookup serial in in-memory catalog → returns `GameEntry`
4. If not found: fall back to fuzzy name search across `name` and `names` fields

## 6. Repository

- **Name:** `db-game-builder`
- **Organization:** `moltbot-kit`
- **CI:** GitHub Actions — pytest on Python 3.10/3.11/3.12 on every push
- **Releases:** Rolling `v1-latest` tag, updated by `build --release`

## 7. Cron

Recommended: weekly `python -m db_game_builder build --release` via GitHub Actions schedule or Hermes cron. The VGSeller app polls on its own cadence — the builder just keeps the release fresh.

## 8. Future Platforms

Adding PS3, PS4, PS5, Xbox, DS, Game Boy, or Steam:

1. Add `[sources.<name>]` block to `game-catalog.toml`
2. If XML uses different tag names, extend `_XML_TO_FIELD` mapping in `fetcher.py`
3. Add platform-specific columns to `games` table via migration
4. Add serial regex patterns to VGSeller's classifier

No architecture changes needed.
