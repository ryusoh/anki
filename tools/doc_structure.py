"""Move Markdown docs safely and validate documentation structure and links."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = "docs"
ARCHIVE_PREFIX = "docs/research/"
# Some sibling repos do not have a curated docs README. When False, index
# coverage is not required; if docs/README.md exists it is still link-checked.
REQUIRE_INDEX = True
KEBAB_MD_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
LINK_RE = re.compile(r"(?P<prefix>!?\[[^\]]*\]\()(?P<target>[^)\s]+)(?P<suffix>(?:\s+[^)]*)?\))")
FILE_MARKDOWN_LINK_RE = re.compile(r"!?\[[^\]]*\]\(file://[^)]+\)")
HTTP_URL_RE = re.compile(r"https?://[^\s)\]]+")
FENCED_CODE_RE = re.compile(r"^```[^\n]*\n.*?^```\s*$", re.MULTILINE | re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
MAX_TEXT_BYTES = 2_000_000
# Historical research prose is not a live link contract. Generated command
# copies are derived from canonical skills and have different relative depths.
EXCLUDED_MARKDOWN_PREFIXES = ("docs/research/", ".claude/")


def _repo_paths(root: Path) -> List[str]:
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return sorted(line for line in result.stdout.splitlines() if line)


def _read_text_corpus(root: Path) -> Dict[str, str]:
    corpus = {}
    for rel in _repo_paths(root):
        path = root / rel
        if not path.is_file():
            continue
        if path.stat().st_size > MAX_TEXT_BYTES:
            continue
        raw = path.read_bytes()
        if b"\0" in raw:
            continue
        try:
            corpus[rel] = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
    return corpus


def _linkable_text(text: str) -> str:
    """Remove code spans so examples of link syntax are not parsed as links."""
    without_fences = FENCED_CODE_RE.sub("", text)
    return INLINE_CODE_RE.sub("", without_fences)


def _is_link_target(target: str) -> bool:
    return target.endswith("/") or bool(Path(target.split("#", 1)[0]).suffix)


def _local_link_path(markdown_path: Path, target: str) -> Optional[Path]:
    if not _is_link_target(target) or target.startswith(
        ("#", "/", "http://", "https://", "file:", "mailto:", "{{", "<")
    ):
        return None
    path_part = target.split("#", 1)[0]
    if not path_part:
        return None
    return markdown_path.parent / unquote(path_part)


def _linked_paths(root: Path, markdown_rel: str, text: str) -> Set[Path]:
    linked = set()
    for match in LINK_RE.finditer(text):
        path = _local_link_path(root / markdown_rel, match.group("target"))
        if path is not None:
            linked.add(path.resolve())
    return linked


def _name_error(name: str) -> Optional[str]:
    if name == "README.md" or KEBAB_MD_RE.fullmatch(name):
        return None
    return "filename must be lowercase kebab-case (README.md excepted)"


def _doc_path_error(relative: str) -> Optional[str]:
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or not relative.startswith("docs/"):
        return "path must stay inside docs/"
    if path.suffix != ".md":
        return "document must use the .md suffix"
    if len(path.parts) == 2:
        return _name_error(path.name)
    if path.parts[1] != "research":
        return "unexpected documentation subdirectory (only docs/research/ is archived)"
    return _name_error(path.name)


def _structure_errors(root: Path) -> List[str]:
    errors = []
    for path in sorted((root / DOCS_DIR).rglob("*.md")):
        relative = path.relative_to(root).as_posix()
        error = _doc_path_error(relative)
        if error:
            errors.append(f"{relative}: {error}")
    return errors


def _reference_errors(root: Path, corpus: Dict[str, str]) -> List[str]:
    errors = []
    for relative, text in sorted(corpus.items()):
        if not relative.endswith(".md"):
            continue
        if relative.startswith(EXCLUDED_MARKDOWN_PREFIXES):
            continue
        linkable_text = _linkable_text(text)
        if FILE_MARKDOWN_LINK_RE.search(linkable_text):
            errors.append(f"{relative}: machine-specific file:// links are not portable")
        for match in LINK_RE.finditer(linkable_text):
            target = match.group("target")
            path = _local_link_path(root / relative, target)
            if path is not None and not path.resolve().exists():
                errors.append(f"{relative}: broken Markdown link {target}")
    return errors


def _index_errors(root: Path) -> List[str]:
    readme = root / DOCS_DIR / "README.md"
    if not readme.is_file():
        if REQUIRE_INDEX:
            return ["docs/README.md: missing documentation index"]
        return []
    linked = _linked_paths(root, "docs/README.md", readme.read_text(encoding="utf-8"))
    missing = []
    for path in sorted((root / DOCS_DIR).glob("*.md")):
        if path.name == "README.md":
            continue
        if path.resolve() not in linked:
            missing.append(path.relative_to(root).as_posix())
    return [f"docs/README.md: living doc is not indexed: {path}" for path in missing]


def check(root: Path = REPO_ROOT) -> List[str]:
    """Return all documentation structure, link, and index violations."""
    corpus = _read_text_corpus(root)
    return sorted(_structure_errors(root) + _reference_errors(root, corpus) + _index_errors(root))


def _replace_outside_http(text: str, old: str, new: str) -> str:
    chunks = []
    end = 0
    for match in HTTP_URL_RE.finditer(text):
        chunks.append(text[end : match.start()].replace(old, new))
        chunks.append(match.group(0))
        end = match.end()
    chunks.append(text[end:].replace(old, new))
    return "".join(chunks)


def _rewrite_relative_links(text: str, markdown_path: Path, source: Path, destination: Path) -> str:
    def replace(match: "re.Match[str]") -> str:
        target = match.group("target")
        path = _local_link_path(markdown_path, target)
        if path is None or path.resolve() != source.resolve():
            return match.group(0)
        fragment = target[len(target.split("#", 1)[0]) :]
        relative = os.path.relpath(destination, markdown_path.parent).replace(os.sep, "/")
        return f"{match.group('prefix')}{relative}{fragment}{match.group('suffix')}"

    return LINK_RE.sub(replace, text)


def _validate_move(root: Path, old: str, new: str) -> Tuple[Path, Path]:
    source = root / old
    destination = root / new
    if not source.is_file():
        raise ValueError(f"source document does not exist: {old}")
    if destination.exists():
        raise ValueError(f"destination already exists: {new}")
    error = _doc_path_error(new)
    if error:
        raise ValueError(f"{new}: {error}")
    return source, destination


def move_document(root: Path, old: str, new: str, *, apply: bool = False) -> Dict[str, str]:
    """Move one doc and return rewritten file contents; write only with apply=True."""
    source, destination = _validate_move(root, old, new)
    corpus = _read_text_corpus(root)
    changed = {}
    for relative, text in sorted(corpus.items()):
        updated = text
        if relative.endswith(".md"):
            updated = _rewrite_relative_links(updated, root / relative, source, destination)
        updated = _replace_outside_http(updated, old, new)
        if source.name != destination.name:
            updated = _replace_outside_http(updated, source.name, destination.name)
        if updated != text:
            changed[relative] = updated
    if apply:
        destination.parent.mkdir(parents=True, exist_ok=True)
        source.rename(destination)
        for relative, content in changed.items():
            output = root / (new if relative == old else relative)
            output.write_bytes(content.encode("utf-8"))
    return changed


def main(argv: Optional[List[str]] = None, *, root: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    move_parser = subparsers.add_parser(
        "move", help="Move a doc and rewrite repo-local references."
    )
    move_parser.add_argument("old")
    move_parser.add_argument("new")
    move_parser.add_argument(
        "--apply", action="store_true", help="Write changes; default is dry-run."
    )
    subparsers.add_parser(
        "check", help="Validate doc naming, structure, links, and README coverage."
    )
    args = parser.parse_args(argv)

    if args.command == "check":
        errors = check(root)
        for error in errors:
            print(f"ERROR {error}")
        print(f"docs-check: {len(errors)} error(s)")
        return int(bool(errors))

    try:
        changed = move_document(root, args.old, args.new, apply=args.apply)
    except ValueError as error:
        parser.error(str(error))
    print(f'{"MOVE" if args.apply else "DRY-RUN"} {args.old} -> {args.new}')
    for relative in changed:
        print(f"UPDATE {relative}")
    if not args.apply:
        print("No files written; rerun with --apply to apply the move.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
