# Cloudflare R2 Sync & Incremental Staging

Private card content (`flds`, `tags`, custom card data, note types, deck configs) is staged locally under `data/cloudflare/` (gitignored, except for `data/cloudflare/hash_map.json`) and uploaded to a private Cloudflare R2 bucket (`anki-content` by default).

See [security-protocol.md](security-protocol.md) for privacy boundaries and [anki-data-fetch.md](anki-data-fetch.md) for public Git exports.

## Staging & bucket layout

```text
data/cloudflare/                  ← Local staging (gitignored except hash_map.json)
├── hash_map.json                 ← Tracked GUID/path → SHA-256 ledger
├── collection/
│   ├── notes.json.gz
│   ├── cards.json.gz             ← Staged by `fetch --stage-r2`
│   ├── reviews/YYYY-MM.json.gz   ← Monthly review partitions (`fetch --stage-r2`)
│   ├── decks.json                ← Staged by `fetch --stage-r2`
│   ├── notetypes.json.gz
│   ├── cards-data.json.gz
│   ├── decks-config.json.gz      ← Staged by direct `upload-to-r2`
│   ├── media-registry.json       ← Staged by direct `upload-to-r2`
│   └── collection-config.json    ← Staged by direct `upload-to-r2`
└── notes/
    └── <note>.json.gz            ← Individual note objects
```

## One-time setup

1. Create an R2 bucket (default name `anki-content`) and an Object Read & Write API token scoped to that bucket.
2. Save credentials in `~/.anki-r2/credentials` (or export `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`):

```bash
mkdir -p ~/.anki-r2
cat > ~/.anki-r2/credentials << 'EOF'
R2_ACCOUNT_ID=your-account-id-here
R2_ACCESS_KEY_ID=your-access-key-id-here
R2_SECRET_ACCESS_KEY=your-secret-key-here
R2_BUCKET=anki-content
EOF
chmod 600 ~/.anki-r2/credentials
```

## Usage

### Makefile targets (recommended)

```bash
make fetch-and-stage-r2   # Export public Git stats + stage R2 files (`fetch --stage-r2 --verbose`)
make fetch-r2-skip-fetch  # Upload already-staged files with orphan sync (`--upload-only --sync --verbose`)
make fetch-r2             # Stage private data from Anki + upload with sync (`--sync --verbose`)
make verify-r2            # Read-only audit of hash_map.json against the live R2 bucket
```

`make precommit-fix` chains `make fetch-r2-skip-fetch` and `make graph-push` in the background (pass `SKIP_R2=1` to skip R2 upload).

### Direct scripts

```bash
# Stage & upload (incremental by default; add --sync to delete orphaned notes)
python3 data/anki/upload-to-r2 --sync --verbose

# Stage only, or upload already-staged files
python3 data/anki/upload-to-r2 --stage-only --verbose
python3 data/anki/upload-to-r2 --upload-only --sync --verbose

# Preview changes without uploading or deleting
python3 data/anki/upload-to-r2 --dry-run --verbose

# Force full upload (ignore hash_map.json; -f/--force is deprecated)
python3 data/anki/upload-to-r2 --full --verbose

# Minimal output
python3 data/anki/upload-to-r2 -q

# Download a single note by GUID
python3 data/anki/download-from-r2 <guid> --verbose
python3 data/anki/download-from-r2 <guid> --output note.json
```

## Incremental staging & `hash_map.json`

Instead of re-staging and re-uploading all 161K+ notes on every run, `data/anki/fetch` and `data/anki/upload-to-r2` compare SHA-256 content hashes against `data/cloudflare/hash_map.json`:

- **Note hashes** cover `flds`, `tags`, and `mid` (excluding `guid`, `mod`, `usn`, and `csum` so metadata-only touches do not trigger re-uploads).
- **Safe to track in Git:** `hash_map.json` stores only public GUIDs/R2 keys and one-way SHA-256 digests — never card content. `make precommit-fix` commits it automatically after a successful R2 sync.
- **Do not delete `data/cloudflare/` routinely.** Losing `hash_map.json` causes `upload-to-r2` to treat every note as unseen and re-upload all 161K+ files. Restore a damaged map from Git instead (`git checkout -- data/cloudflare/hash_map.json`).
- **Only successful uploads are recorded.** Failed or interrupted uploads (including `NET_DEADLINE` timeouts) stay out of `hash_map.json` (saved every 1,000 notes and at completion), so the next run resumes incrementally (`data/anki/tests/test_failed_upload_hash_map.py`).
- **Canonical JSON hashing for collection files.** Both `fetch` and `upload-to-r2` (`_canonical_collection_hash`) hash `json.dumps(content, sort_keys=True, ensure_ascii=False)` — never raw `.gz` bytes, whose gzip mtime header changes on every rewrite (`data/anki/tests/test_upload_only_content_hash.py`).

## Orphan deletion (`--sync`)

Deleted Anki notes remain in R2 until cleaned up with `--sync`:

- `--sync` lists objects under `notes/` in R2, deletes any object missing from local `data/cloudflare/notes/`, and uploads new/changed notes.
- Omit `--sync` to skip listing and orphan deletion when you only need a fast incremental upload.
- Use `--dry-run` first if you want to inspect pending uploads before mutating R2.

## Troubleshooting

- **Audit map vs. live bucket:** run `make verify-r2` (exit `0` = consistent, `2` = poisoned entries present in `hash_map.json` but absent from R2). Delete poisoned keys and rerun `make fetch-r2-skip-fetch`, or restore `hash_map.json` from Git.
- **Missing `boto3`:** install dependencies into `.venv` with `make install`.
- **Force full re-upload:** run `python3 data/anki/upload-to-r2 --full --verbose` (no need to delete `hash_map.json`).
