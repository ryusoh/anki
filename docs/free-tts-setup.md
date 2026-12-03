# Free Neural TTS for `awesome_tts`

`awesome_tts/` adds three free neural TTS services for Japanese and English (`edgetts`, `voicevox`, `kokoro`), pinned at the top of the service dropdown with a `★` marker and bold label.

> Background design and API survey: [research/free-tts-services-spec.md](research/free-tts-services-spec.md) and [research/free-tts-apis.md](research/free-tts-apis.md).

## Editor button behavior

- **Single click** — runs the zero-dialog flow (`awesometts/quicktts.py`):
  1. Reads and sanitizes the `Front` field using AwesomeTTS's `addon.strip.from_note`.
  2. Auto-detects Japanese vs. English (`awesometts/langdetect.py`).
  3. Generates audio with the primary engine (`edge-tts`: `ja-JP-NanamiNeural` / `en-US-AvaNeural`), retrying once through a detected local proxy on network errors.
  4. Automatically fails over to the local backup engine on failure (`ja` → VOICEVOX on `localhost:50021`, `en` → Kokoro).
  5. Copies the audio into `collection.media` and appends `[sound:<file>.mp3]` to the `Back` field, showing a tooltip naming the engine used (or both failures if both fail).
- **Double click** (within 300 ms) — opens the standard `gui.EditorGenerator` dialog.

## Fork & runtime dependency setup

- **Auto-update disabled:** `awesome_tts/meta.json` sets `"update_enabled": false` (pinned by `awesome_tts/tests/`) so AnkiWeb updates cannot overwrite local changes.
- **Zero-setup `edge-tts` bootstrap:** `awesometts/deps.py` puts `<Anki2>/awesome_tts_deps/` on `sys.path` and installs `edge-tts` into it in a background thread if missing (cross-installing wheels for Anki's Python version).

## Local engine setup

The primary `edge-tts` engine needs no manual setup. Backup engines are optional, local-only (never auto-downloaded due to size), and only needed if you want offline/outage failover.

### VOICEVOX (Japanese backup, `localhost:50021`)

**App:** download VOICEVOX from <https://voicevox.hiroshiba.jp/> and launch it; the app starts its engine on `:50021` automatically.

**Headless engine only (verified 2026-08-01, engine 0.25.2, ~1.8 GB):**

```sh
curl -LO "https://github.com/VOICEVOX/voicevox_engine/releases/download/0.25.2/voicevox_engine-macos-arm64-0.25.2.7z.001"
brew install sevenzip                       # macOS has no built-in 7z
mv voicevox_engine-macos-arm64-0.25.2.7z.001 voicevox.7z   # single-part archive
7z x voicevox.7z
./macos-arm64/run &                          # listens on :50021
```

Verify with `curl http://localhost:50021/version`. The service picks the first speaker/style returned by `/speakers`.

### Kokoro (English backup)

Kokoro requires native `espeak-ng` plus Python packages installed into `awesome_tts_deps/` for Anki's frozen Python (note: `torch` is ~100 MB+, and the voice model downloads from Hugging Face on first synthesis; this local path is documented but untested on the primary machine):

```sh
brew install espeak-ng
python3 -m pip install --target "$HOME/Library/Application Support/Anki2/awesome_tts_deps" \
    --only-binary=:all: --python-version 3.9 \
    --platform macosx_11_0_arm64 --platform macosx_11_0_universal2 \
    --platform macosx_10_13_universal2 --platform macosx_10_9_universal2 \
    kokoro soundfile torch
```
