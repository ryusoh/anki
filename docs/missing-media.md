# Missing Media Files

Why a card can show a `[sound:...]` reference but play nothing, how to confirm
it, and how to recover. Written after a 2026-08 incident where 24 referenced
audio files turned out to be absent from `collection.media` — initially feared
to be caused by a batch card edit, proven to predate it.

## Symptoms vs. causes

A silent play button means the **file** is gone; a missing play button means
the **reference** is gone. They have different causes, so check which one you
have first. References live in note fields; files live in
`~/Library/Application Support/Anki2/<profile>/collection.media/`.

The [broken media cleanup add-on](../broken_media_cleanup/config.md) removes
references to missing local images, audio, and video after a successful media
sync. To keep the references while diagnosing or recovering files, set
`remove_missing_references` to `false` before syncing. If cleanup just ran,
use **Edit → Undo** to restore the note fields. The add-on lists the affected
filenames under **ツール → 破損メディアの整理 → 前回の整理結果**.

After a successful normal collection sync followed by media sync, the add-on
also moves unreferenced media older than 24 hours to Anki's trash. Disable
`trash_unused_media` to keep these files. To recover files, disable automatic
cleanup and restore the trash from **Tools → Check Media**. Undo restores
note edits only.

If a filename changed, check the cleanup report for an old-to-new filename
mapping. With `deduplicate_media` enabled, the add-on redirects references
to the most frequently referenced byte-identical copy before trashing the
others. To reverse this, disable automatic cleanup, undo the note update
immediately and restore the files from **Tools → Check Media**.

After both syncs succeed, `deduplicate_references` keeps the first reference
to each local file **in each field**, including repeats created by filename
redirects. A recording used on both sides stays in both fields. This step
leaves the file in place. It skips cloze fields and media players with
alternate sources or fallback content. Elements hidden by the `hidden`
attribute or inline `display: none` or `visibility: hidden` styles do not
count toward the first occurrence. To keep intentional repeats, turn
this setting off and use **Edit → Undo** immediately after cleanup.

When the add-on removes a broken, missing, or repeated media reference, it
also removes the line or formatting wrapper that the deletion emptied.
For example, `A<br>[sound:gone.mp3]<br>B` becomes `A<br>B`. If a removed
block separated two pieces of text, a line break keeps them apart. Existing blank
lines and empty tags stay in place. Filename changes alone leave the layout
untouched. **Edit → Undo** restores the references and layout together.

If removing references leaves every field without text or media, cleanup adds
the `cf` tag. Whitespace, line breaks and empty formatting tags don't count as
content. Cleanup preserves existing tags and skips notes that were already
empty. Search for `tag:cf` in Browse to review tagged notes. **Edit → Undo**
reverses the tag addition and field edits together. Set `tag_empty_notes` to
`false` to turn off tagging while keeping reference cleanup enabled.

To list every referenced-but-missing file (read-only, run from repo root):

```bash
python3 - <<'EOF'
import sqlite3, os, re
media = os.path.expanduser('~/Library/Application Support/Anki2/LZ/collection.media')
con = sqlite3.connect(os.path.expanduser('~/Library/Application Support/Anki2/LZ/collection.anki2'))
missing = set()
for (flds,) in con.execute('SELECT flds FROM notes'):
    for ref in re.findall(r'\[sound:([^\[\]]+)\]', flds):
        if not os.path.exists(os.path.join(media, ref)):
            missing.add(ref)
print('\n'.join(sorted(missing)))
EOF
```

To prove a batch edit didn't remove references, compare `[sound:` counts per
note against a backup (see "Backups exclude media" below for how to open one):

```python
old = {nid: flds.count('[sound:') for nid, flds in backup.execute('SELECT id, flds FROM notes')}
new = {nid: flds.count('[sound:') for nid, flds in live.execute('SELECT id, flds FROM notes')}
lost = [nid for nid in old if new.get(nid, 0) < old[nid]]  # [] means no refs lost
```

## Zero-byte files (poisoned TTS cache)

A different failure mode: the file **exists** but is 0 bytes, so the card
plays silence. Cause: a TTS download fails mid-stream and leaves an empty file
at AwesomeTTS's cache path; the next fetch treated it as a cache hit and copied
the empty file onto the card. Fixed at the source on 2026-08-12
(`awesome_tts/awesometts/router.py` — a cache hit now requires a non-empty
file), but files poisoned before the fix stay broken until repaired.

Sweep for them (both locations):

```bash
find ~/Library/Application\ Support/Anki2/addons21/awesome_tts/user_files/cache \
     ~/Library/Application\ Support/Anki2/LZ/collection.media -size 0 -name "*.mp3"
```

Repair one (Anki running, AnkiConnect up): delete the 0-byte file from both
the cache and `collection.media`, regenerate the clip with the same voice the
add-on uses, then store it and re-point the note's `[sound:]` tag:

```bash
# edge-tts is importable from the add-on's deps dir; afinfo confirms real audio
PYTHONPATH=~/Library/Application\ Support/Anki2/awesome_tts_deps python3 -c "
import asyncio, edge_tts
asyncio.run(edge_tts.Communicate('WORD', voice='en-US-AvaNeural').save('/tmp/word.mp3'))"
afinfo /tmp/word.mp3  # 'estimated duration' must be > 0
```

```python
rpc('storeMediaFile', filename='edgetts-WORD.mp3', data=<base64 of the mp3>)
rpc('updateNoteFields', note={'id': NOTE_ID, 'fields': {'Back': back.replace(dead_tag, f'[sound:{fname}]')}})
```

## What actually causes missing files

- **Illegal-in-filenames characters (`*`, `?`, `:`, `"`, `<`, `>`, `|`).**
  Illegal on Windows/Android, so such files can't survive a multi-platform
  sync fleet (cf. AnkiDroid issue #8148 — special characters in media
  filenames break sync). Tell-tale: EVERY referenced `*`-named file is missing
  while no `*`-named file exists on disk at all. Prevention: never put `*` in
  a media filename; rename existing ones (`dou3 dou3*2.mp3` →
  `dou3 dou3-2.mp3`) in both the field reference and the filename.
- **Incomplete media sync.** Notes sync as text immediately; media syncs
  separately and lags or silently fails on slow networks. The reference
  arrives; the file never does. If the origin device is then wiped or
  reinstalled, the file is gone for good.
- **Check Media → delete unused, at the wrong moment.** It deletes files not
  referenced by any note. If it runs on any device while a note is temporarily
  deleted/re-imported (or before the reference is added), the file is marked
  unused and deleted — and media sync propagates deletions to every device.
- **Restoring an automatic backup.** `.colpkg` backups exclude media (the
  embedded `media` index is empty). A restore resurrects the references but
  not the files.

## Backups exclude media

Automatic backups in `~/Library/Application Support/Anki2/<profile>/backups/`
contain only the collection, so they are useless for recovering media — but
useful for forensics. To read one: unzip the `.colpkg`, then
`zstd -d collection.anki21b -o col.db` (the real data is in the zstd-compressed
`.anki21b`; the plain `collection.anki2` beside it is a ~50 KB stub).

## Recovery

1. **Another device still plays the card?** Sync from it (one-way upload if
   needed: Anki → Preferences → Syncing → "On next sync, force changes in one
   direction"), then sync everywhere else.
2. **TTS-generated files** (`azure-*.mp3`, `googletts-*.mp3`): just regenerate
   them with the awesome_tts add-on.
3. **Manual recordings**: re-record. `Tools → Check Media` enumerates every
   referenced-but-missing file; it can also tag the affected notes.
