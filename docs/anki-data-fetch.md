# Anki Data Fetch

Export anonymized Anki collection statistics and scheduling metadata from the local SQLite database into Git-friendly JSON files under `data/anki/` (optionally staging private content for Cloudflare R2).

See [security-protocol.md](security-protocol.md) for privacy rules and [r2-sync.md](r2-sync.md) for R2 staging and upload.

## Quick start

```bash
make fetch                  # Export public Git stats (`python3 data/anki/fetch`)
make fetch-and-stage-r2     # Also stage private R2 content (`--stage-r2 --verbose`)

# Direct CLI
python3 data/anki/fetch -q          # Minimal output
python3 data/anki/fetch -v          # Detailed output
python3 data/anki/fetch --stage-r2  # Stage R2 private content under data/cloudflare/
python3 data/anki/fetch --help
```

## Output files (`data/anki/`)

| File                      | Description                                            |
| ------------------------- | ------------------------------------------------------ |
| `cards.json.gz`           | Current card states (due, interval, ease, reps, etc.)  |
| `notes.json.gz`           | Anonymized note metadata (`id`, `guid`, `mid`, `csum`) |
| `decks.json`              | Deck names and IDs                                     |
| `reviews/YYYY-MM.json.gz` | Monthly review history partitions                      |

Files are only rewritten when their JSON content changes, keeping historical monthly review partitions immutable in Git.

### Preserved vs. excluded

- **Preserved:** card scheduling fields, review history timestamps/ease/duration, deck hierarchy, note `guid`/`mid`/`csum`.
- **Excluded (stays private in Anki / R2):** `flds` (card questions and answers), `tags`, and local media files (`collection.media/`).

## Layout

```text
data/anki/
├── fetch                  # CLI entrypoint
├── export_for_git.py      # Public Git export logic
├── security_check.py      # Pre-commit private-data scanner (`make security`)
├── upload-to-r2           # Private R2 staging & sync
├── cards.json.gz
├── notes.json.gz
├── decks.json
└── reviews/
    └── YYYY-MM.json.gz
```

## Fetch lag (SQLite WAL)

After editing or reviewing cards in Anki, `make fetch` may not reflect those changes for several seconds to a few minutes. This is caused by SQLite Write-Ahead Logging (WAL), not a network or API delay.

`data/anki/fetch` copies Anki's live SQLite file (`~/Library/Application Support/Anki2/<profile>/collection.anki2`) with `shutil.copy2()` and queries the copy. When Anki runs:

1. Recent writes go to `collection.anki2-wal` rather than immediately to `collection.anki2`.
2. `collection.anki2` is updated only when Anki checkpoints the WAL (at ~1000 pages / ~4 MB, on collection close/profile switch, on AnkiWeb sync, or periodically when idle).
3. Reading the live WAL alongside a running Anki process risks lock contention and corruption, so copying the main DB file is intentional for a consistent snapshot.

| Scenario                      | Typical lag                                         |
| ----------------------------- | --------------------------------------------------- |
| Rapid reviewing (many cards)  | A few seconds (WAL fills and auto-checkpoints)      |
| Single card edit              | Up to a few minutes (waits for idle checkpoint)     |
| After closing Anki or syncing | None (checkpoint runs on close and on AnkiWeb sync) |

To force immediate visibility before `make fetch`, trigger an AnkiWeb sync in Anki or close Anki (never force-quit Anki from scripts).

## Troubleshooting

- **"No Anki collection found":** ensure Anki is installed with a profile at `~/Library/Application Support/Anki2/<profile>/collection.anki2`.
- **Permission errors:** verify read permissions on the profile directory or wait for any concurrent collection write to finish.
