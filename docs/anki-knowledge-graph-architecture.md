# Anki Knowledge Graph Architecture

## Overview

This system builds a **knowledge relationship graph** from Anki cards while keeping the actual card content private. The architecture splits data between:

- **GitHub** (public): Anonymized metadata, scheduling stats, review history (`data/anki/`)
- **Cloudflare R2** (private): Full card content (`flds`, `tags`, templates) and exported public graph JSONs (`graph/*_public.json`)
- **Local Machine**: Knowledge graph analysis/exports (`graph/*.py` → gitignored `graph/*.json`)

Related guides: [anki-data-fetch.md](anki-data-fetch.md), [r2-sync.md](r2-sync.md), [graph-analysis-guide.md](graph-analysis-guide.md), and [security-protocol.md](security-protocol.md).

## Data Flow

```text
┌─────────────────────────────────────────────────────────────────────┐
│                         Anki Desktop App                            │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  collection.anki2 (SQLite)                                   │   │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────┐   │   │
│  │  │   notes     │  │   cards     │  │      revlog         │   │   │
│  │  │  - id       │  │  - id       │  │  - id               │   │   │
│  │  │  - guid ★   │  │  - nid →    │  │  - cid →            │   │   │
│  │  │  - flds     │  │  - did      │  │  - ease             │   │   │
│  │  │  - tags     │  │  - due      │  │  - ivl              │   │   │
│  │  │  - mid      │  │  - reps     │  │  - ...              │   │   │
│  │  └─────────────┘  └─────────────┘  └─────────────────────┘   │   │
│  │                                                              │   │
│  │  collection.media/ (images, audio)                           │   │
│  └──────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              │ data/anki/fetch (--stage-r2)
                              │
              ┌───────────────┴───────────────┐
              │                               │
              ▼                               ▼
┌───────────────────────────┐   ┌───────────────────────────────────┐
│      GitHub Repo          │   │      Cloudflare R2 (Private)      │
│      (Public/Private)     │   │                                   │
│                           │   │  notes/{guid_hash}.json.gz        │
│  data/anki/               │   │  ┌─────────────────────────────┐  │
│  ├── notes.json.gz        │   │  │ guid: "hNb(y8)oa*"          │  │
│  │   ┌─────────────────┐  │   │  │ flds: "Q: ... A: ..."       │  │
│  │   │ guid (★ bridge) │  │   │  │ tags: ["math", "calc"]      │  │
│  │   │ mid             │  │   │  └─────────────────────────────┘  │
│  │   │ id              │  │   │                                   │
│  │   │ csum            │  │   │  collection/*                     │
│  │   │ ...             │  │   │  Access: API credentials only     │
│  │   └─────────────────┘  │   └───────────────────────────────────┘
│  │                        │                 │
│  ├── cards.json.gz        │                 │ graph/*.py (local)
│  ├── decks.json           │                 ▼
│  └── reviews/             │   ┌───────────────────────────────────┐
│      └── YYYY-MM.json.gz  │   │  graph/ (gitignored *.json)       │
└───────────────────────────┘   │  ├── graph_data.json              │
                                │  ├── history_data.json            │
                                │  └── *_public.json (→ R2)         │
                                └───────────────────────────────────┘
```

## Data Split

### GitHub (Public - Anonymized)

| File                            | Content                           | Purpose             |
| ------------------------------- | --------------------------------- | ------------------- |
| `data/anki/notes.json.gz`       | Note metadata **without content** | Note IDs / GUIDs    |
| `data/anki/cards.json.gz`       | Card scheduling data              | Learning stats      |
| `data/anki/decks.json`          | Deck hierarchy                    | Organization        |
| `data/anki/reviews/*.json.gz`   | Review history (monthly)          | Learning patterns   |
| `data/cloudflare/hash_map.json` | GUID/path → SHA-256 digests       | Incremental R2 sync |

_(Note: `graph/*.json` outputs are gitignored and never committed to GitHub; public graph exports `graph/graph_data_public.json` and `graph/history_data_public.json` are uploaded to R2 via `make graph-push`.)_

**Fields in `notes.json.gz`:**

```json
{
  "id": 1214225649796, // Internal DB ID
  "guid": "hNb(y8)oa*", // ★ Stable identifier (bridge to R2)
  "mid": 1569057594173, // Note type ID
  "mod": 1664855079, // Modified timestamp
  "usn": 12673, // Sync sequence number
  "csum": 2651014713, // Field checksum
  "flags": 0 // User flags
}
```

**Excluded from GitHub:**

- ❌ `flds` - Actual card content (questions, answers)
- ❌ `tags` - User tags
- ❌ Media files (images, audio)

### Cloudflare R2 (Private - Full Content)

**Bucket structure** (staged by `data/anki/fetch --stage-r2` and `data/anki/upload-to-r2`):

```text
anki-content/
├── collection/
│   ├── notes.json.gz             # All notes (flds, tags, data)
│   ├── cards.json.gz             # Card scheduling data (`fetch --stage-r2`)
│   ├── reviews/YYYY-MM.json.gz   # Monthly reviews (`fetch --stage-r2`)
│   ├── decks.json                # Deck hierarchy (`fetch --stage-r2`)
│   ├── notetypes.json.gz         # Note type templates, CSS
│   ├── cards-data.json.gz        # Cards with custom data field
│   ├── decks-config.json.gz      # Deck configurations (direct upload-to-r2)
│   ├── media-registry.json       # Media file references (direct upload-to-r2)
│   └── collection-config.json    # Collection metadata (direct upload-to-r2)
└── notes/
    └── <note>.json.gz            # Individual note lookup
```

**Structure:**

```json
// collection/notes.json.gz
[
  {
    "id": 1214225649796,
    "guid": "hNb(y8)oa*",
    "mid": 1569057594173,
    "flds": "What is calculus?::The study of continuous change...",
    "tags": "math calculus important",
    "data": ""
  }
]

// notes/{guid}.json.gz
{
  "guid": "hNb(y8)oa*",
  "mid": 1569057594173,
  "flds": "What is calculus?::The study of continuous change...",
  "tags": "math calculus important",
  "data": ""
}

// collection/notetypes.json.gz
[
  {
    "id": 1569057594173,
    "name": "Basic",
    "config": {
      "css": ".card { font-family: ... }",
      "templates": [
        {"name": "Card 1", "qfmt": "{% raw %}{{Front}}{% endraw %}", "afmt": "{% raw %}{{Back}}{% endraw %}"}
      ],
      "flds": [{"name": "Front"}, {"name": "Back"}]
    }
  }
]
```

## The Bridge: `guid`

The `guid` field is the **only link** between GitHub and R2:

| Property       | Value                              |
| -------------- | ---------------------------------- |
| **Format**     | 9-character base64-like string     |
| **Stability**  | Never changes (even across syncs)  |
| **Uniqueness** | Unique per note                    |
| **Public**     | Yes (in GitHub)                    |
| **Sensitive**  | No (meaningless without R2 access) |

### How It Works

```text
GitHub                          R2
 ┌─────────────────┐           ┌─────────────────────────┐
 │ notes.json.gz   │           │ notes/hNb(y8)oa*.json.gz│
 │                 │           │                         │
 │ guid: "hNb(...)"│──────────▶│ { guid: "hNb(...)",     │
 │ mid: 1569...    │  lookup   │   flds: "...",          │
 │                 │           │   tags: [...] }         │
 └─────────────────┘           └─────────────────────────┘
```

## Local Workflow

```bash
# 1. Fetch anonymized Git data + stage private R2 content
make fetch-and-stage-r2

# 2. Upload staged private content to R2 (with orphan sync)
make fetch-r2-skip-fetch

# 3. Analyze or export the knowledge graph locally
make graph-analyze
make graph-local

# 4. Export and push anonymized public graph data to R2
make graph-push
```

## Knowledge Graph Structure

### Nodes (from Notes)

```json
{
  "id": "hNb(y8)oa*", // note.guid
  "type": "note",
  "mid": 1569057594173, // note type
  "card_count": 2, // number of cards from this note
  "decks": [456, 789], // deck IDs (from cards)
  "first_seen": 1234567890, // note.mod
  "review_count": 45, // aggregated from revlog
  "avg_ease": 2.5 // aggregated from revlog
}
```

### Edges (Relationships)

| Type              | From | To   | Weight |
| ----------------- | ---- | ---- | ------ |
| `shared_deck`     | note | note | 1.0    |
| `shared_notetype` | note | note | 1.0    |
| `same_note`       | card | card | 1.0    |
| `in_deck`         | note | deck | 1.0    |

## Security Model

| Component             | Visibility      | Access Control         |
| --------------------- | --------------- | ---------------------- |
| GitHub repo           | Public/Private  | GitHub auth            |
| R2 bucket             | Private         | API credentials        |
| `guid`                | Public          | Meaningless without R2 |
| Card content (`flds`) | Never on GitHub | R2 credentials only    |
| Tags                  | Never on GitHub | R2 credentials only    |

## Storage Costs (Cloudflare R2)

| Item                     | Size        | Cost/Month  |
| ------------------------ | ----------- | ----------- |
| Full notes (108 MB text) | ~108 MB     | $0.0015     |
| Media files (optional)   | 5.2 GB      | $0.078      |
| **Total (text only)**    | **~0.1 GB** | **~$0.002** |

## Files

| File                           | Purpose                                                                                   |
| ------------------------------ | ----------------------------------------------------------------------------------------- |
| `data/anki/fetch`              | Fetches Anki DB, exports Git stats, stages R2 files                                       |
| `data/anki/upload-to-r2`       | Uploads private content to R2 incrementally (`--sync`)                                    |
| `data/anki/download-from-r2`   | Downloads a single note by GUID from R2                                                   |
| `data/anki/verify-hash-map.py` | Audits `hash_map.json` against the live R2 bucket                                         |
| `graph/builder.py`             | Builds directed graphs and computes per-deck PageRank (`tol=1e-12`, `max_iter=500`)       |
| `graph/references.py`          | Finds within-deck references via `pyahocorasick` with Unicode boundaries and DF filtering |
| `graph/analyze.py`             | CLI PageRank & graph inspection (`make graph-analyze`)                                    |
| `graph/export_data.py`         | Exports `graph_data*.json` with 10-dp per-deck PageRank and `CACHE_VERSION = 5`           |
| `graph/export_history.py`      | Exports sorted daily review history (skips `type=4`/`ease=0`, 04:00 local rollover)       |
| `graph/pagerank_report.py`     | Writes daily/top-N Markdown reports to `data/pagerank/` (run by `make graph-local`)       |
| `graph/upload_public.py`       | Uploads `graph/*_public.json` to R2 (`make graph-push`)                                   |

## Downstream Consumers (Sibling Repos)

External tools consume `graph/graph_data.json` filtered to `deck == "金融"` using long/short keys (`id`, `label`/`l`, `deck`/`d`, `pagerank`/`p`, `source`/`s`, `target`/`t`, `weight`/`w`):

| Repo               | File                                      | Reads / cache invalidation                                                             |
| ------------------ | ----------------------------------------- | -------------------------------------------------------------------------------------- |
| `~/dev/fund`       | `scripts/analysis/anki_prior.py`          | `pagerank` + `links`; cache `.agents/state/anki_prior_cache.json.gz` (`mtime_ns:size`) |
| `~/dev/fund`       | `scripts/analysis/anki_screener_seed.py`  | Uses `anki_prior` percentiles (`max(PR_pct, deg_pct)`); `make anki-diag`               |
| `~/dev/fund`       | `.agents/skills/anki-capture/SKILL.md`    | Calls `~/dev/anki/.venv/bin/python3 ~/dev/anki/graph/analyze.py --deck F`              |
| `~/dev/networking` | `tools/research/anki_graph_bridge.py`     | Loads `金融` nodes/links for hub lookup, 1-hop neighbors, and chunk scoring            |
| `~/dev/networking` | `tools/research/anki_density_baseline.py` | Top-k GUIDs + lexicon; `research/.anki_density_baseline.json` (first-1MB SHA-256)      |
| `~/dev/networking` | `tools/research/anki_retention.py`        | Top-quartile `pagerank` gaps/stable hubs joined with live or staged review stats       |
| `~/dev/networking` | `tools/research/anki_generator.py`        | Adds `score_chunk_pagerank` onto directory priority weights                            |

Runtime notes: `pyahocorasick>=2.0` (`requirements.txt`) avoids O(N²) fallback in `graph/references.py`; `fa2-modified` is optional at import time and only required to run ForceAtlas2 layout inside `graph/export_data.py`.

## Future Extensions

1. **Encrypted R2 storage** - Encrypt content before upload
2. **Automatic R2 sync** - GitHub Action to upload on push
3. **Graph visualization** - Web UI showing knowledge relationships
4. **Tag-based edges** - Connect notes by shared tags (from R2)
5. **Content similarity** - Analyze `flds` for semantic relationships
