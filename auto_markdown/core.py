"""Convert markdown-formatted text in Anki field HTML to rendered HTML.

Anki stores field content as HTML with ``<br>`` line breaks. This module
splits on those boundaries, recognises markdown syntax (headings, bold,
italic, inline code, lists, blockquotes, horizontal rules), and converts
each pattern to the corresponding HTML tag.

Ground rules (from docs/creating-an-addon.md "Field HTML reality"):

- Only ``<br>`` is a line break; literal ``\\n`` is whitespace.
- If nothing changed, the original is returned **byte-identical**.
- Already-converted HTML (``<h4>``, ``<b>``, ``<code>``) and MathJax
  (``\\(…\\)``, ``\\[…\\]``, ``<anki-mathjax>``) are left untouched.
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

# Split HTML on <br> variants, preserving delimiters for reassembly.
_BR_SPLIT_RE = re.compile(r"(<br\s*/?>)", re.IGNORECASE)

# Heading: line starts with 1-6 '#' then mandatory space.
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")

# Unordered list item: line starts with '- ', '* ', or '+ ' ('---' is checked
# as <hr> first). The marker's trailing spaces may be stored as &nbsp; entities.
_UL_RE = re.compile(r"^(?:[-*+])(?:\s|&nbsp;)+(.+)$")

# Ordered list item: line starts with '1. ', '2. ', etc.
_OL_RE = re.compile(r"^\d+\.\s+(.+)$")

# Horizontal rule: exactly '---', '***', or '___' (with optional trailing space).
_HR_RE = re.compile(r"^(-{3,}|\*{3,}|_{3,})\s*$")

# Blockquote: line starts with '>' or '&gt;' followed by whitespace/&nbsp; or EOL.
_BQ_RE = re.compile(r"^(?:>|&gt;)(?:(?:\s|&nbsp;)+(.*)|$)")

# Inline patterns — applied within a line.
# Bold **...**  (non-greedy, no newlines).
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
# Italic *...* (single asterisk, after bold handled). Flanking rules keep
# math notation literal: the opener can't follow an ASCII letter or digit
# (C*-代数, a*b), the content can't end in whitespace (记为 *) and can't
# span arbitrary HTML tags (furigana <rt>*</rt> placeholders, *...<h3>...*,
# *...<span>...*), though balanced inline <b>...</b> spans (already
# converted or produced by _BOLD_RE) are allowed inside italic text.
# The closer can't be followed by an ASCII word character; CJK prose
# does not require spaces around emphasis.
_BOLD_SPAN_RE = r"<b\b[^>]*>[^*<]*</b>"
_ITALIC_EDGE = rf"(?:[^\s*<]|{_BOLD_SPAN_RE})"
_ITALIC_INNER = rf"(?:[^*<]|{_BOLD_SPAN_RE})"
_ITALIC_RE = re.compile(
    rf"(?<![A-Za-z0-9*])\*({_ITALIC_EDGE}(?:{_ITALIC_INNER}*?{_ITALIC_EDGE})?)\*(?![A-Za-z0-9_*])",
    re.IGNORECASE,
)
# Inline code `...` (backtick pairs, not inside <code> already) and existing <code>...</code> spans.
_CODE_RE = re.compile(r"`([^`]+?)`")
_EXISTING_CODE_RE = re.compile(r"<code\b[^>]*>.*?</code>", re.IGNORECASE | re.DOTALL)

# Already-converted patterns — skip to guarantee idempotency.
_ALREADY_HEADING_RE = re.compile(r"^\s*<h[1-6][^>]*>", re.IGNORECASE)
_MATHJAX_RE = re.compile(r"\\[(\[(]|<anki-mathjax", re.IGNORECASE)
_MATHJAX_BLOCKS_RE = re.compile(
    # \(...\), \[...\], <anki-mathjax>...</anki-mathjax>, and $...$/$$...$$
    # (the dollar branch is filtered by _looks_like_dollar_math at use site,
    # so currency pairs like $5 ... $10 stay unprotected).
    r"(\\\(.*?\\\)|\\\[.*?\\\]|<anki-mathjax[^>]*>.*?</anki-mathjax>"
    r"|(?<!\\)\$\$?[^$\n]+?\$\$?)",
    re.IGNORECASE,
)

_TEXT_GROUP_STRIP_RE = re.compile(r"\\text\{[^}]*\}")
_LATEX_COMMAND_STRIP_RE = re.compile(r"\\[a-zA-Z]+")
_PROSE_WORD_RE = re.compile(r"[a-zA-Z]{3,}")


def _looks_like_dollar_math(inner: str) -> bool:
    """A $...$ span worth shielding from markdown: it holds a star or
    backtick markdown could mangle ($*$, $a*b$) and reads like math — no
    English prose words once \text{} groups and LaTeX commands are removed
    (prose between two currency amounts fails this)."""
    if not any(c in inner for c in "*`"):
        return False
    stripped = _LATEX_COMMAND_STRIP_RE.sub("", _TEXT_GROUP_STRIP_RE.sub("", inner))
    return _PROSE_WORD_RE.search(stripped) is None


# ---------------------------------------------------------------------------
# Inline conversion
# ---------------------------------------------------------------------------


def _convert_inline(text: str) -> str:
    """Convert inline markdown (bold, italic, code) to HTML tags.

    Order matters: code first (protect content), then bold, then italic.
    Already-converted content is skipped.
    """
    if not text:
        return text

    # Find and protect MathJax blocks.
    mathjax_blocks: list[str] = []

    def protect_mathjax(match):
        block = match.group(0)
        if block.startswith("$") and not _looks_like_dollar_math(block.strip("$")):
            return block
        placeholder = f"__MATHJAX_PLACEHOLDER_{len(mathjax_blocks)}__"
        mathjax_blocks.append(block)
        return placeholder

    protected_text = _MATHJAX_BLOCKS_RE.sub(protect_mathjax, text)

    # Inline code first — protect code content (both existing <code>...</code>
    # and newly converted `...`) from bold/italic conversion while letting outer
    # *...* or **...** wrap code spans cleanly.
    code_blocks: list[str] = []

    def shield_code(block: str) -> str:
        placeholder = f"__CODE_PLACEHOLDER_{len(code_blocks)}__"
        code_blocks.append(block)
        return placeholder

    if "<code" in protected_text.lower():
        protected_text = _EXISTING_CODE_RE.sub(lambda m: shield_code(m.group(0)), protected_text)

    if "`" in protected_text:
        protected_text = _CODE_RE.sub(
            lambda m: shield_code(f"<code>{m.group(1)}</code>"),
            protected_text,
        )

    # Bold **...** → <b>...</b>
    if "**" in protected_text:
        protected_text = _BOLD_RE.sub(r"<b>\1</b>", protected_text)

    # Italic *...* → <i>...</i>  (only after bold is handled)
    if "*" in protected_text and "<i>" not in protected_text.lower():
        protected_text = _ITALIC_RE.sub(r"<i>\1</i>", protected_text)

    # Restore <code>...</code> blocks before MathJax blocks.
    for idx, block in enumerate(code_blocks):
        placeholder = f"__CODE_PLACEHOLDER_{idx}__"
        protected_text = protected_text.replace(placeholder, block)

    # Restore MathJax blocks.
    for idx, block in enumerate(mathjax_blocks):
        placeholder = f"__MATHJAX_PLACEHOLDER_{idx}__"
        protected_text = protected_text.replace(placeholder, block)

    return protected_text


# ---------------------------------------------------------------------------
# Line-level conversion
# ---------------------------------------------------------------------------


def _convert_line(line: str) -> tuple[str, str]:
    """Convert a single logical line of markdown to HTML.

    Returns (converted_html, line_type) where line_type is one of:
    'heading', 'ul', 'ol', 'hr', 'bq', 'normal'.
    """
    stripped = line.strip()

    # Skip already-converted headings.
    if _ALREADY_HEADING_RE.match(stripped):
        return (line, "normal")

    # Horizontal rule (must check before ul, since '***' overlaps '*').
    m = _HR_RE.match(stripped)
    if m:
        return ("<hr>", "hr")

    # Heading.
    m = _HEADING_RE.match(stripped)
    if m:
        level = len(m.group(1))
        content = _convert_inline(m.group(2))
        return (f"<h{level}>{content}</h{level}>", "heading")

    nbsp_stripped = _LEADING_WS_NBSP_RE.sub("", line).strip()

    # Unordered list item.
    m = _UL_RE.match(nbsp_stripped)
    if m:
        content = _convert_inline(m.group(1))
        return (f"<li>{content}</li>", "ul")

    # Ordered list item.
    m = _OL_RE.match(stripped)
    if m:
        content = _convert_inline(m.group(1))
        return (f"<li>{content}</li>", "ol")

    # Blockquote — keep raw inner line so `_assemble` can run the full
    # markdown pipeline (lists, headings, code blocks, nested quotes, inline).
    m = _BQ_RE.match(nbsp_stripped)
    if m:
        return (m.group(1) or "", "bq")

    # Normal line — just apply inline conversion.
    return (_convert_inline(line), "normal")


# ---------------------------------------------------------------------------
# Code Blocks & Tables Parsing Helpers
# ---------------------------------------------------------------------------


# A code fence glued onto preceding HTML with no <br> before it — same paste
# artifact as the table-row case below (e.g. `</ul>```assembly`). Without
# splitting, `_parse_code_blocks` never sees the fence start the part.
# The separator between the tag and the fence may be &nbsp; entities, not
# just whitespace (e.g. `</ol>&nbsp;&nbsp; ```go`).
_BLOCK_BOUNDARY_CODE_FENCE_RE = re.compile(
    r"^(.*</?(?:div|ul|ol|li|p|blockquote|h[1-6])\b[^>]*>)(?:\s|&nbsp;)*((?:<code\b[^>]*>)?```[^\n]*)$",
    re.IGNORECASE | re.DOTALL,
)

# The mirror image: a (possibly &nbsp;-indented) fence glued onto FOLLOWING
# block HTML with no <br> (e.g. a closing fence as `&nbsp;&nbsp; ```<ol>...`).
_BLOCK_BOUNDARY_CODE_FENCE_PREFIX_RE = re.compile(
    r"^((?:\s|&nbsp;)*(?:<code\b[^>]*>)?```[A-Za-z0-9_+#.-]*)((?:\s|&nbsp;)*</?(?:div|ul|ol|li|p|blockquote|h[1-6])\b[^\n]*)$",
    re.IGNORECASE | re.DOTALL,
)

_STRIP_CODE_TAGS_RE = re.compile(r"</?(?:code|span)\b[^>]*>", re.IGNORECASE)

# Structural <div> boundary tags glued onto a code line (e.g. the last code
# line when the closing fence lives in its own nested <div>:
# `int b = sizeof(str);</div><div>`). Literal <div> in code is stored escaped,
# so real div tags inside a fence are Anki line wrappers, not code content.
_CODE_LINE_DIV_EDGE_RE = re.compile(r"^(?:</?div\b[^>]*>)+|(?:</?div\b[^>]*>)+$", re.IGNORECASE)

# Fences pasted with &nbsp; indentation (e.g. `&nbsp;&nbsp; ```go`) — the
# entity is not whitespace, so str.strip() alone cannot reveal the fence.
_STRIP_EDGE_WS_RE = re.compile(r"^(?:\s|&nbsp;)+|(?:\s|&nbsp;)+$")

# An opening fence is only ever a bare fence plus a simple language token;
# anything richer after the ``` (HTML tags, prose) means the fence is glued
# to adjacent content and must not open a code block.
_CODE_FENCE_RE = re.compile(r"^```[A-Za-z0-9_+#.-]*$")


def _split_glued_code_fences(parts: list[tuple[str, bool]]) -> list[tuple[str, bool]]:
    """Splits opening/closing fences glued onto adjacent HTML into own parts."""
    result: list[tuple[str, bool]] = []
    for content, is_br in parts:
        if is_br:
            result.append((content, is_br))
            continue
        pieces = [content]
        m = _BLOCK_BOUNDARY_CODE_FENCE_RE.match(content)
        if m:
            pieces = [m.group(1), m.group(2)]
        for piece in pieces:
            m2 = _BLOCK_BOUNDARY_CODE_FENCE_PREFIX_RE.match(piece)
            if m2:
                result.append((m2.group(1), False))
                result.append((m2.group(2), False))
            else:
                result.append((piece, False))
    return result


# An existing <pre> block spans multiple <br>-separated parts when it was
# produced by an earlier conversion (code lines are joined with <br>). Such a
# span must pass through untouched: `#` comment lines inside would otherwise
# convert to <h1> headings on a repeat pass.
_PRE_OPEN_RE = re.compile(r"<pre\b", re.IGNORECASE)
_PRE_CLOSE_RE = re.compile(r"</pre\s*>", re.IGNORECASE)


def _collect_existing_pre(
    parts: list[tuple[str, bool]], i: int
) -> tuple[list[tuple[str, str]], int] | None:
    """Join a <pre>…</pre> span split across parts back into one part.

    Returns (pieces, next_index) when parts[i] opens a <pre> that only
    closes in a later part, else None. Content before the opening tag and
    after the closing tag is split off as 'text' so it converts normally;
    the span itself is emitted as 'normal' (pass-through, non-block) so
    spacing around it is treated exactly as if the parts had never been
    joined — keeping repeat conversions byte-stable.
    """
    content, is_br = parts[i]
    if is_br:
        return None
    # The relevant <pre> is the LAST one opened in this part: earlier ones
    # closed within the part, while the last may only close in a later part.
    opens = list(_PRE_OPEN_RE.finditer(content))
    if not opens or _PRE_CLOSE_RE.search(content, opens[-1].end()):
        return None
    prefix = content[: opens[-1].start()]
    collected = [content[opens[-1].start() :]]
    j = i + 1
    while j < len(parts):
        c2 = parts[j][0]
        close = _PRE_CLOSE_RE.search(c2)
        j += 1
        if close:
            collected.append(c2[: close.end()])
            pieces: list[tuple[str, str]] = []
            if prefix:
                pieces.append((prefix, "text"))
            pieces.append(("".join(collected), "normal"))
            if c2[close.end() :]:
                pieces.append((c2[close.end() :], "text"))
            return pieces, j
        collected.append(c2)
    return None


def _parse_code_blocks(parts: list[tuple[str, bool]]) -> list[tuple[str, str]]:
    """Identifies code blocks in the parts list.

    parts is a list of (content, is_br).
    Returns a list of (content, type) where type is 'code_block', 'br',
    'text', or 'normal' (pass-through for existing <pre> spans).
    """
    result: list[tuple[str, str]] = []
    i = 0
    n = len(parts)
    while i < n:
        content, is_br = parts[i]
        if is_br:
            result.append((content, "br"))
            i += 1
            continue

        existing_pre = _collect_existing_pre(parts, i)
        if existing_pre is not None:
            pieces, i = existing_pre
            result.extend(pieces)
            continue

        clean_content = _STRIP_CODE_TAGS_RE.sub("", content)
        stripped = _STRIP_EDGE_WS_RE.sub("", clean_content)
        if _CODE_FENCE_RE.match(stripped):
            lang = stripped[3:]
            # Find the closing ```
            j = i + 1
            code_lines: list[str] = []
            closed = False
            while j < n:
                c2, is_br2 = parts[j]
                if is_br2:
                    code_lines.append(c2)
                    j += 1
                    continue
                clean_c2 = _STRIP_CODE_TAGS_RE.sub("", c2)
                if _STRIP_EDGE_WS_RE.sub("", clean_c2) == "```":
                    closed = True
                    break
                line = _CODE_LINE_DIV_EDGE_RE.sub("", clean_c2)
                if line:
                    code_lines.append(line)
                j += 1

            if closed:
                # Strip leading/trailing <br>s
                if code_lines and _BR_SPLIT_RE.match(code_lines[0]):
                    code_lines.pop(0)
                if code_lines and _BR_SPLIT_RE.match(code_lines[-1]):
                    code_lines.pop()
                code_content = "".join(code_lines)
                class_attr = f' class="language-{lang}"' if lang else ""
                style = (
                    'style="background-color: #1e1e1e; color: #d4d4d4; padding: 12px 16px; '
                    'border-radius: 6px; overflow-x: auto; font-family: SFMono-Regular, Consolas, '
                    'Liberation Mono, Menlo, monospace; font-size: 0.85em; line-height: 1.5; margin: 10px 0;"'
                )
                code_html = f"<pre {style}><code{class_attr}>{code_content}</code></pre>"
                result.append((code_html, "code_block"))
                i = j + 1
                continue

        result.append((content, "text"))
        i += 1
    return result


_BQ_TAG_RE = re.compile(r"<(/?)blockquote\b([^>]*)>", re.IGNORECASE)
_MAX_BQ_DEPTH = 16


def _inside_pre_or_code(text: str, pos: int) -> bool:
    """Return True if `pos` sits inside an unclosed <pre> or <code> tag in `text`."""
    low = text[:pos].lower()
    return low.rfind("<pre") > low.rfind("</pre") or low.rfind("<code") > low.rfind("</code")


def _find_blockquote_open(text: str, start: int = 0) -> re.Match[str] | None:
    """Return the first <blockquote...> open tag in `text[start:]` outside <pre>/<code>."""
    for m in _BQ_TAG_RE.finditer(text, start):
        if m.group(1) == "" and not _inside_pre_or_code(text, m.start()):
            return m
    return None


def _find_matching_blockquote_close(
    parts: list[tuple[str, str]],
    start_idx: int,
    first_text: str,
    open_end: int,
) -> tuple[int, str, str, str] | None:
    """Find the matching </blockquote> for an open tag ending at `open_end`."""
    depth = 1
    for m in _BQ_TAG_RE.finditer(first_text, open_end):
        if _inside_pre_or_code(first_text, m.start()):
            continue
        if m.group(1) == "/":
            depth -= 1
            if depth == 0:
                return (
                    start_idx,
                    first_text[open_end : m.start()],
                    m.group(0),
                    first_text[m.end() :],
                )
        else:
            depth += 1

    inner_chunks = [first_text[open_end:]]
    j = start_idx + 1
    while j < len(parts):
        c2, k2 = parts[j]
        if k2 != "text":
            inner_chunks.append(c2)
            j += 1
            continue
        for m in _BQ_TAG_RE.finditer(c2):
            if _inside_pre_or_code(c2, m.start()):
                continue
            if m.group(1) == "/":
                depth -= 1
                if depth == 0:
                    inner_chunks.append(c2[: m.start()])
                    return (
                        j,
                        "".join(inner_chunks),
                        m.group(0),
                        c2[m.end() :],
                    )
            else:
                depth += 1
        inner_chunks.append(c2)
        j += 1
    return None


def _collect_existing_blockquotes(
    parts: list[tuple[str, str]], _depth: int = 0
) -> list[tuple[str, str]]:
    """Isolate existing <blockquote>...</blockquote> spans and convert inner markdown.

    Spans are emitted as 'normal' (pass-through, non-block) so surrounding
    <br> spacings stay byte-identical on repeat runs while preventing inner
    block markers (like `* ` bullets) from bleeding past `</blockquote>`.
    """
    if _depth >= _MAX_BQ_DEPTH:
        return parts

    result: list[tuple[str, str]] = []
    i = 0
    n = len(parts)
    while i < n:
        content, kind = parts[i]
        if kind != "text" or "<blockquote" not in content.lower():
            result.append((content, kind))
            i += 1
            continue

        cur = content
        cur_idx = i
        while cur:
            open_m = _find_blockquote_open(cur)
            if open_m is None:
                result.append((cur, "text"))
                cur_idx += 1
                break
            matched = _find_matching_blockquote_close(parts, cur_idx, cur, open_m.end())
            if matched is None:
                result.append((cur, "text"))
                cur_idx += 1
                break
            close_idx, inner, close_tag, suffix = matched
            prefix = cur[: open_m.start()]
            if prefix:
                result.append((prefix, "text"))
            converted_inner = _convert_markdown_field(inner, _depth=_depth + 1)
            result.append((f"{open_m.group(0)}{converted_inner}{close_tag}", "normal"))
            if suffix:
                cur = suffix
                cur_idx = close_idx
            else:
                cur_idx = close_idx + 1
                break
        i = cur_idx
    return result


def _is_table_row(content: str) -> bool:
    stripped = content.strip()
    return stripped.startswith("|") and stripped.endswith("|") and len(stripped) > 1


def _is_separator_row(content: str) -> bool:
    if not _is_table_row(content):
        return False
    cells = [c.strip() for c in content.split("|")[1:-1]]
    if not cells:
        return False
    for cell in cells:
        if not cell:
            return False
        if not re.match(r"^:?-+:?$", cell):
            return False
    return True


# ---------------------------------------------------------------------------
# Leaf <div> line normalization
# ---------------------------------------------------------------------------

# Match top-level <div> open/close tags so we can detect leaf-<div>-per-line
# fields (Anki's paste sometimes produces these instead of <br> separators).
_DIV_TAG_RE = re.compile(r"<(/?)div(\b[^>]*)>", re.IGNORECASE)

# Block-level tags inside a <div> mean it is structural, not a leaf line.
_BLOCK_TAG_IN_DIV_RE = re.compile(
    r"<(/?)(?:div|p|ul|ol|li|blockquote|h[1-6]|pre|table|hr)\b",
    re.IGNORECASE,
)

# Strip trailing <br> tags (and surrounding whitespace) from a leaf line's
# content before joining leaf lines with <br>.
_TRAILING_BR_RE = re.compile(r"(?:<br\s*/?>|\s)+$", re.IGNORECASE)


def _strip_trailing_br(content: str) -> str:
    return _TRAILING_BR_RE.sub("", content)


def _has_block_markdown(content: str) -> bool:
    """Return True if a leaf <div>'s content starts with a block markdown marker."""
    stripped = _STRIP_CODE_TAGS_RE.sub("", content).strip()
    nbsp_stripped = _LEADING_WS_NBSP_RE.sub("", stripped).strip()
    return (
        stripped.startswith("```")
        or _HEADING_RE.match(stripped) is not None
        or _UL_RE.match(nbsp_stripped) is not None
        or _OL_RE.match(stripped) is not None
        or _BQ_RE.match(nbsp_stripped) is not None
        or _HR_RE.match(stripped) is not None
        or _is_table_row(stripped)
    )


def _top_level_divs(html: str) -> list[tuple[int, int, str, bool]]:
    """Return (start, end, content, is_leaf) for each top-level <div>."""
    intervals: list[tuple[int, int, str, bool]] = []
    depth = 0
    top_start: int | None = None
    content_start = 0

    for m in _DIV_TAG_RE.finditer(html):
        if m.group(1) == "/":
            if depth > 0:
                depth -= 1
                if depth == 0 and top_start is not None:
                    content = html[content_start : m.start()]
                    is_leaf = _BLOCK_TAG_IN_DIV_RE.search(content) is None
                    intervals.append((top_start, m.end(), content, is_leaf))
                    top_start = None
        else:
            if depth == 0:
                top_start = m.start()
                content_start = m.end()
            depth += 1
    return intervals


def _normalize_top_level_leaf_div_runs(html: str) -> str:
    """Unwrap consecutive top-level leaf <div> lines into <br>-separated text.

    Anki sometimes stores multi-line fields as `<div>line</div><div>line</div>`
    instead of `line<br>line`. The rest of the markdown pipeline only splits on
    `<br>`, so those lines are invisible. This helper converts a run of leaf
    `<div>` elements into the `<br>` representation the pipeline expects, but
    only when the run contains a block-level markdown marker (code fence,
    heading, list, blockquote, HR, or table). Plain prose stays untouched so
    the byte-identical no-op guarantee is preserved for non-markdown fields.
    """
    intervals = _top_level_divs(html)

    if not intervals:
        return html

    result_parts: list[str] = []
    last = 0
    run_contents: list[str] = []
    run_start: int | None = None
    run_end = 0
    run_has_marker = False

    def flush() -> None:
        nonlocal last, run_has_marker
        if run_contents and run_has_marker:
            assert run_start is not None
            result_parts.append(html[last:run_start])
            cleaned = [_strip_trailing_br(c) for c in run_contents]
            result_parts.append("<br>".join(cleaned))
            last = run_end
        run_contents.clear()
        run_has_marker = False

    for start, end, content, is_leaf in intervals:
        if is_leaf:
            if not run_contents:
                run_start = start
            run_contents.append(content)
            run_end = end
            if _has_block_markdown(content):
                run_has_marker = True
        else:
            flush()
            result_parts.append(html[last:start])
            result_parts.append(html[start:end])
            last = end
            run_start = None

    flush()
    result_parts.append(html[last:])
    return "".join(result_parts)


# ---------------------------------------------------------------------------
# Un-fenced code pastes in a single leaf <div>
# ---------------------------------------------------------------------------

# A line indented with at least two &nbsp; groups — pasted-code indentation.
_CODE_DIV_INDENT_RE = re.compile(r"^(?:(?:\s|&nbsp;)*&nbsp;){2}")

# Unambiguous code-declaration keywords at the start of a (dedented) line.
_CODE_DIV_KEYWORD_RE = re.compile(
    r"^(?:class|def|import|from|public|private|protected|static|void|function|package)\b"
)

_LEADING_WS_NBSP_RE = re.compile(r"^(?:\s|&nbsp;)+")


def _is_code_like_leaf_div(content: str) -> bool:
    """True if a leaf <div>'s <br>-separated lines look like un-fenced code.

    Requires several non-empty lines, multiple lines indented with &nbsp;
    entities (pasted-code indentation), and at least one line starting with
    a code keyword — so plain prose never qualifies.
    """
    non_empty = 0
    indented = 0
    keywords = 0
    for part in _BR_SPLIT_RE.split(content):
        if _BR_SPLIT_RE.match(part):
            continue
        text = _STRIP_CODE_TAGS_RE.sub("", part)
        if not text.replace("&nbsp;", "").strip():
            continue
        non_empty += 1
        if _CODE_DIV_INDENT_RE.match(text):
            indented += 1
        if _CODE_DIV_KEYWORD_RE.match(_LEADING_WS_NBSP_RE.sub("", text)):
            keywords += 1
    return non_empty >= 4 and indented >= 3 and keywords >= 1


def _wrap_code_like_leaf_divs(html: str) -> str:
    """Wrap un-fenced code pastes stored in a single leaf <div> in ``` fences.

    LeetCode-style starter code pasted without fences is stored as one <div>
    with <br> line breaks and &nbsp; indentation; its `# comment` lines would
    otherwise convert to <h1> headings. Wrapping the div in fences lets the
    regular code-block pipeline render it.
    """
    if "<div" not in html.lower() or "<br" not in html.lower():
        return html
    low = html.lower()
    result_parts: list[str] = []
    last = 0
    for start, end, content, is_leaf in _top_level_divs(html):
        # A <div> nested inside a <pre> is pre content, not a paste wrapper.
        in_pre = low.rfind("<pre", 0, start) > low.rfind("</pre", 0, start)
        if is_leaf and not in_pre and _is_code_like_leaf_div(content):
            result_parts.append(html[last:start])
            result_parts.append("```<br>" + _strip_trailing_br(content) + "<br>```")
            last = end
    if not result_parts:
        return html
    result_parts.append(html[last:])
    return "".join(result_parts)


# A table row glued onto preceding HTML with no <br> before it — Anki's
# paste sometimes opens/closes a block tag (e.g. `</ul><div>`) right before
# a table's first row instead of inserting <br>. `.*` is greedy so this
# anchors on the LAST such tag, which is the boundary immediately before
# the row; inline tags (<b>, <i>, ...) that can legitimately appear inside
# a cell are not in the tag set, so they can't be mistaken for the boundary.
_BLOCK_BOUNDARY_TABLE_ROW_RE = re.compile(
    r"^(.*</?(?:div|ul|ol|li|p|blockquote|h[1-6])\b[^>]*>)\s*(\|.+\|)\s*$",
    re.IGNORECASE | re.DOTALL,
)


def _split_leading_block_boundary_row(parts: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Splits a table row glued onto preceding HTML into (prefix, row) parts.

    Without this, a part like `</ul><div>| a | b |` fails `_is_table_row`
    (it doesn't start with '|'), so `_parse_tables` never sees the row.
    """
    result: list[tuple[str, str]] = []
    for content, kind in parts:
        if kind == "text" and not _is_table_row(content):
            m = _BLOCK_BOUNDARY_TABLE_ROW_RE.match(content)
            if m and _is_table_row(m.group(2).strip()):
                result.append((m.group(1), "text"))
                result.append((m.group(2).strip(), "text"))
                continue
        result.append((content, kind))
    return result


# Unordered list item or blockquote glued onto a closing block tag with no <br>
# before it (typically because `_clean_spacings` stripped `<br>` around a
# converted block while leaving an `&nbsp;`-indented marker unconverted).
_GLUED_LIST_SPLIT_RE = re.compile(
    r"(</(?:div|ul|ol|p|blockquote|h[1-6])\s*>|<hr\b[^>]*>)" r"((?:\s|&nbsp;)*[-*+](?:\s|&nbsp;)+)",
    re.IGNORECASE,
)
_GLUED_BQ_PREFIX_RE = re.compile(r"^((?:\s|&nbsp;)*(?:>|&gt;)(?:\s|&nbsp;)+)")
_GLUED_BQ_SPLIT_RE = re.compile(
    r"(</(?:div|ul|ol|p|blockquote|h[1-6])\s*>)" r"((?:\s|&nbsp;)*(?:>|&gt;)(?:\s|&nbsp;)+)",
    re.IGNORECASE,
)
_BLOCK_TAG_BOUNDARY_RE = re.compile(
    r"</?(?:div|ul|ol|li|p|blockquote|h[1-6]|pre|table|hr|dl|dt|dd)\b[^>]*>",
    re.IGNORECASE,
)


def _inside_open_item_or_dd(prefix: str, closing_tag: str) -> bool:
    """True when `prefix` leaves an open <dd>/<dt>/<pre>/<blockquote>, or an
    open <li> / list line around a non-list closing tag (so inline markup isn't split)."""
    low = prefix.lower()
    if (
        low.rfind("<dd") > low.rfind("</dd")
        or low.rfind("<dt") > low.rfind("</dt")
        or low.rfind("<pre") > low.rfind("</pre")
        or low.rfind("<blockquote") > low.rfind("</blockquote")
    ):
        return True
    if closing_tag.startswith(("</ol", "</ul")):
        return False
    if low.rfind("<li") > low.rfind("</li"):
        return True
    cleaned = _LEADING_WS_NBSP_RE.sub("", prefix).strip()
    return bool(_UL_RE.match(cleaned) or _OL_RE.match(cleaned))


def _split_glued_markers(
    parts: list[tuple[str, str]],
    split_re: re.Pattern[str],
    leading_re: re.Pattern[str] | None = None,
) -> list[tuple[str, str]]:
    """Split markdown block lines glued onto adjacent block HTML with no <br>."""
    result: list[tuple[str, str]] = []
    for content, kind in parts:
        if kind != "text":
            result.append((content, kind))
            continue

        remaining = content
        search_from = 0
        while remaining:
            if leading_re is not None and search_from == 0:
                lead = leading_re.match(remaining)
                if lead:
                    next_block = _BLOCK_TAG_BOUNDARY_RE.search(remaining, lead.end())
                    if (
                        next_block
                        and remaining[lead.end() : next_block.start()].replace("&nbsp;", "").strip()
                    ):
                        result.append((remaining[: next_block.start()], "text"))
                        remaining = remaining[next_block.start() :]
                        continue
            m = split_re.search(remaining, search_from)
            if not m:
                result.append((remaining, "text"))
                break
            prefix = remaining[: m.start(2)]
            closing_tag = m.group(1).lower()
            if _inside_open_item_or_dd(prefix, closing_tag):
                search_from = m.end()
                continue
            next_block = _BLOCK_TAG_BOUNDARY_RE.search(remaining, m.end())
            item_end = next_block.start() if next_block else len(remaining)
            item_body = remaining[m.end() : item_end]
            if not item_body.replace("&nbsp;", "").strip():
                search_from = m.end()
                continue
            if prefix:
                result.append((prefix, "text"))
            result.append((remaining[m.start(2) : item_end], "text"))
            remaining = remaining[item_end:]
            search_from = 0
    return result


_BLOCK_SEP_BEFORE_UL_RE = re.compile(
    r"(<h([1-6])\b[^>]*>(?:(?!</?h[1-6]\b).)*?</h\2\s*>|<hr\b[^>]*>)"
    r"(?=(?:\s|&nbsp;)*[-*+](?:\s|&nbsp;)+)",
    re.IGNORECASE | re.DOTALL,
)
_LI_CLOSE_RE = re.compile(r"</li>", re.IGNORECASE)
_UNSAFE_ITEM_INNER_TAG_RE = re.compile(
    r"</?(?:li|ul|ol|div|p|h[1-6]|hr|pre|table|blockquote)\b",
    re.IGNORECASE,
)


def _open_enclosing_list_tag(prefix: str) -> str | None:
    """Return 'ul' or 'ol' if `prefix` leaves an open <li> inside an open list."""
    low = prefix.lower()
    ul_open, ul_close = low.rfind("<ul"), low.rfind("</ul")
    ol_open, ol_close = low.rfind("<ol"), low.rfind("</ol")
    list_tag: str | None = None
    list_pos = -1
    if ul_open > ul_close:
        list_tag, list_pos = "ul", ul_open
    if ol_open > ol_close and ol_open > list_pos:
        list_tag, list_pos = "ol", ol_open
    if list_tag is None or low.rfind("<li") <= max(low.rfind("</li"), list_pos):
        return None
    if (
        low.rfind("<dd") > max(low.rfind("</dd"), list_pos)
        or low.rfind("<dt") > max(low.rfind("</dt"), list_pos)
        or low.rfind("<pre") > max(low.rfind("</pre"), list_pos)
        or low.rfind("<blockquote") > max(low.rfind("</blockquote"), list_pos)
    ):
        return None
    return list_tag


def _unwrap_heading_list_in_li(parts: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Unwrap <hN>...</hN> or <hr> + glued bullet trapped inside an open <li> or list line."""
    result: list[tuple[str, str]] = []
    for content, kind in parts:
        if kind != "text":
            result.append((content, kind))
            continue
        remaining = content
        search_from = 0
        while remaining:
            m = _BLOCK_SEP_BEFORE_UL_RE.search(remaining, search_from)
            if not m:
                result.append((remaining, "text"))
                break
            prefix = remaining[: m.start(1)]
            list_tag = _open_enclosing_list_tag(prefix)
            after = remaining[m.end(1) :]
            if list_tag is None:
                cleaned = _LEADING_WS_NBSP_RE.sub("", prefix).strip()
                if _UL_RE.match(cleaned) or _OL_RE.match(cleaned):
                    result.append((prefix, "text"))
                    result.append((m.group(1), "text"))
                    remaining = after
                    search_from = 0
                    continue
                search_from = m.end(1)
                continue
            close_li = _LI_CLOSE_RE.search(after)
            if close_li is None:
                search_from = m.end(1)
                continue
            bullet_text = after[: close_li.start()]
            if _UNSAFE_ITEM_INNER_TAG_RE.search(bullet_text):
                search_from = m.end(1)
                continue
            m_ul = _UL_RE.match(_LEADING_WS_NBSP_RE.sub("", bullet_text).strip())
            if not m_ul:
                search_from = m.end(1)
                continue
            result.append((f"{prefix}</li></{list_tag}>", "text"))
            result.append((m.group(1), "text"))
            rest = after[close_li.end() :]
            rest_lstrip = rest.lstrip()
            close_list_prefix = f"</{list_tag}>"
            if rest_lstrip.lower().startswith(close_list_prefix):
                result.append((bullet_text, "text"))
                remaining = rest_lstrip[len(close_list_prefix) :]
            elif rest_lstrip.lower().startswith("<li"):
                remaining = f"<{list_tag}><li>{m_ul.group(1)}</li>{rest_lstrip}"
            else:
                result.append((bullet_text, "text"))
                remaining = f"<{list_tag}>{rest}"
            search_from = 0
    return result


def _split_glued_list_items(parts: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Split unordered list items glued onto adjacent block HTML with no <br>."""
    return _split_glued_markers(parts, _GLUED_LIST_SPLIT_RE)


def _split_glued_blockquotes(parts: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Split blockquote lines glued onto adjacent block HTML with no <br>."""
    return _split_glued_markers(parts, _GLUED_BQ_SPLIT_RE, leading_re=_GLUED_BQ_PREFIX_RE)


def _parse_alignment(cell: str) -> str:
    cell = cell.strip()
    if cell.startswith(":") and cell.endswith(":"):
        return "center"
    elif cell.startswith(":"):
        return "left"
    elif cell.endswith(":"):
        return "right"
    return ""


def _parse_tables(parts: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Groups table rows and parses them into HTML tables."""
    result: list[tuple[str, str]] = []
    i = 0
    n = len(parts)
    while i < n:
        content, kind = parts[i]
        if kind != "text" or not _is_table_row(content):
            result.append((content, kind))
            i += 1
            continue

        # Found candidate header row. Look ahead for separator.
        has_sep = False
        sep_index = -1

        j = i + 1
        if j < n and parts[j][1] == "br":
            j += 1
        if j < n and parts[j][1] == "text" and _is_separator_row(parts[j][0]):
            has_sep = True
            sep_index = j

        if not has_sep:
            result.append((content, kind))
            i += 1
            continue

        # Parse alignments from separator
        sep_content = parts[sep_index][0]
        sep_cells = [c.strip() for c in sep_content.split("|")[1:-1]]
        alignments = [_parse_alignment(c) for c in sep_cells]
        num_cols = len(sep_cells)

        # Parse header row
        header_cells = [c.strip() for c in content.split("|")[1:-1]]
        while len(header_cells) < num_cols:
            header_cells.append("")
        header_cells = header_cells[:num_cols]

        header_html_parts = []
        for col_idx, cell in enumerate(header_cells):
            align = alignments[col_idx] if col_idx < len(alignments) else ""
            align_css = f"text-align: {align};" if align else ""
            style = f'style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; {align_css}"'
            cell_html = _convert_inline(cell)
            header_html_parts.append(f"<th {style}>{cell_html}</th>")

        thead_html = f"<thead><tr>{''.join(header_html_parts)}</tr></thead>"

        tbody_rows = []
        curr = sep_index + 1

        while curr < n:
            if parts[curr][1] == "br":
                curr += 1
                continue

            if (
                parts[curr][1] == "text"
                and _is_table_row(parts[curr][0])
                and not _is_separator_row(parts[curr][0])
            ):
                row_content = parts[curr][0]
                row_cells = [c.strip() for c in row_content.split("|")[1:-1]]
                while len(row_cells) < num_cols:
                    row_cells.append("")
                row_cells = row_cells[:num_cols]

                row_html_parts = []
                for col_idx, cell in enumerate(row_cells):
                    align = alignments[col_idx] if col_idx < len(alignments) else ""
                    align_css = f"text-align: {align};" if align else ""
                    style = f'style="border: 1px solid #ccc; padding: 6px 10px; {align_css}"'
                    cell_html = _convert_inline(cell)
                    row_html_parts.append(f"<td {style}>{cell_html}</td>")
                tbody_rows.append(f"<tr>{''.join(row_html_parts)}</tr>")
                curr += 1
            else:
                break

        tbody_html = f"<tbody>{''.join(tbody_rows)}</tbody>" if tbody_rows else ""
        table_html = f'<table style="border-collapse: collapse;">{thead_html}{tbody_html}</table>'

        result.append((table_html, "table"))
        i = curr

    return result


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


BLOCK_KINDS = {"heading", "ul", "ol", "table", "code_block", "bq", "hr"}


def _clean_spacings(parts: list[tuple[str, str]]) -> list[str]:
    """Cleans up redundant spacings next to block elements and collapses spaces."""
    result: list[str] = []
    i = 0
    n = len(parts)
    while i < n:
        text, kind = parts[i]
        # Check if this starts a spacing sequence
        if kind == "br" or (kind == "normal" and not text.strip().replace("&nbsp;", "")):
            j = i
            br_count = 0
            while j < n:
                t2, k2 = parts[j]
                if k2 == "br":
                    br_count += 1
                    j += 1
                elif k2 == "normal" and not t2.strip().replace("&nbsp;", ""):
                    j += 1
                else:
                    break

            # Determine if adjacent to a block element
            touches_block = False
            if i > 0 and parts[i - 1][1] in BLOCK_KINDS:
                touches_block = True
            if j < n and parts[j][1] in BLOCK_KINDS:
                touches_block = True

            if touches_block:
                # Subtract 2 <br>s since paragraph breaks are implicit due to block margins.
                new_br_count = max(0, br_count - 2)
            else:
                new_br_count = br_count

            for _ in range(new_br_count):
                result.append("<br>")
            i = j
        else:
            result.append(text)
            i += 1
    return result


def _upgrade_existing_tables(html: str) -> str:
    """Upgrades old unstyled <table> elements to the new styled layout."""
    if "table" not in html.lower():
        return html

    # 1. Bare <table> -> <table style="border-collapse: collapse;">
    html = re.sub(
        r"<table>",
        r'<table style="border-collapse: collapse;">',
        html,
        flags=re.IGNORECASE,
    )

    # 2. Upgrade <th> with alignment parsing
    def upgrade_th(m):
        attrs = m.group(1) or ""
        if "border:" in attrs and "padding:" in attrs:
            return m.group(0)
        align_css = ""
        m_align = re.search(r"text-align:\s*(\w+);?", attrs)
        if m_align:
            align_css = f"text-align: {m_align.group(1)};"

        style = f'style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; {align_css}"'
        return f"<th {style}>"

    html = re.sub(r"<th\b([^>]*)>", upgrade_th, html, flags=re.IGNORECASE)

    # 3. Upgrade <td> with alignment parsing
    def upgrade_td(m):
        attrs = m.group(1) or ""
        if "border:" in attrs and "padding:" in attrs:
            return m.group(0)
        align_css = ""
        m_align = re.search(r"text-align:\s*(\w+);?", attrs)
        if m_align:
            align_css = f"text-align: {m_align.group(1)};"

        style = f'style="border: 1px solid #ccc; padding: 6px 10px; {align_css}"'
        return f"<td {style}>"

    html = re.sub(r"<td\b([^>]*)>", upgrade_td, html, flags=re.IGNORECASE)

    return html


def _upgrade_existing_code_blocks(html: str) -> str:
    """Upgrades old unstyled <pre> elements to the new dark-styled layout."""
    if "<pre" not in html.lower():
        return html

    def upgrade_pre(m):
        attrs = m.group(1) or ""
        if "background:" in attrs or "background-color:" in attrs:
            return m.group(0)

        style = (
            'style="background-color: #1e1e1e; color: #d4d4d4; padding: 12px 16px; '
            'border-radius: 6px; overflow-x: auto; font-family: SFMono-Regular, Consolas, '
            'Liberation Mono, Menlo, monospace; font-size: 0.85em; line-height: 1.5; margin: 10px 0;"'
        )
        other_attrs = attrs.strip()
        if other_attrs:
            return f"<pre {style} {other_attrs}>"
        return f"<pre {style}>"

    html = re.sub(r"<pre\b([^>]*)>", upgrade_pre, html, flags=re.IGNORECASE)
    return html


# Stray structural <div> tags inside a <pre> block — the broken intermediate
# older code wrote when a closing fence lived in its own <div> and the div
# boundary tags were glued onto the last code line
# (`<pre ...><code>...</div><div></code></pre>`). Literal <div> in code is
# stored escaped, so real div tags inside <pre> are never intended content.
_PRE_BLOCK_RE = re.compile(r"<pre\b[^>]*>.*?</pre>", re.IGNORECASE | re.DOTALL)
_DIV_TAG_ANY_RE = re.compile(r"</?div\b[^>]*>", re.IGNORECASE)


def _clean_stray_div_tags_in_pre(html: str) -> str:
    """Strips stray structural <div> tags from inside <pre> blocks."""
    if "<pre" not in html.lower() or "<div" not in html.lower():
        return html
    return _PRE_BLOCK_RE.sub(lambda m: _DIV_TAG_ANY_RE.sub("", m.group(0)), html)


def _upgrade_existing_blockquotes(html: str) -> str:
    """Upgrades old unstyled <blockquote> elements to the new styled layout."""
    if "<blockquote" not in html.lower():
        return html

    def upgrade_blockquote(m):
        attrs = m.group(1) or ""
        if "border-left:" in attrs:
            return m.group(0)

        style = (
            'style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; '
            'background-color: rgba(150, 150, 150, 0.08);"'
        )
        other_attrs = attrs.strip()
        if other_attrs:
            return f"<blockquote {style} {other_attrs}>"
        return f"<blockquote {style}>"

    html = re.sub(r"<blockquote\b([^>]*)>", upgrade_blockquote, html, flags=re.IGNORECASE)
    return html


def convert_markdown_field(html: str) -> str:
    """Convert markdown syntax in an Anki field to HTML.

    Splits the field on ``<br>`` boundaries, converts each logical line,
    groups consecutive list items into ``<ul>``/``<ol>`` wrappers, and
    reassembles. Returns the original string byte-identical if nothing
    changed.

    Args:
        html: Raw HTML content of an Anki field.

    Returns:
        HTML string with markdown converted, or the original if unchanged.
    """
    return _convert_markdown_field(html, _depth=0)


def _convert_markdown_field(html: str, _depth: int = 0) -> str:
    if not html:
        return html

    # Convert leaf-<div>-per-line fields (common after Anki paste) into the
    # <br>-separated representation the rest of the pipeline understands.
    html = _normalize_top_level_leaf_div_runs(html)

    # Fence un-fenced code pastes stored in a single leaf <div> so their
    # `# comment` lines are not converted to headings.
    html = _wrap_code_like_leaf_divs(html)

    # Split on <br>, preserving delimiters.
    split_parts = _BR_SPLIT_RE.split(html)
    parts_tuples = []
    for part in split_parts:
        if _BR_SPLIT_RE.match(part):
            parts_tuples.append((part, True))
        else:
            parts_tuples.append((part, False))

    # Split off opening code fences glued onto preceding HTML with no <br>.
    parts_tuples = _split_glued_code_fences(parts_tuples)

    # Parse code blocks
    parts = _parse_code_blocks(parts_tuples)

    # Isolate existing <blockquote>...</blockquote> spans and convert their
    # inner markdown before tables/lists split across </blockquote>.
    parts = _collect_existing_blockquotes(parts, _depth=_depth)

    # Split off table rows glued onto preceding HTML with no <br>.
    parts = _split_leading_block_boundary_row(parts)

    # Parse tables
    parts = _parse_tables(parts)

    # Unwrap headings or <hr> + glued bullets trapped inside an open <li>, then split
    # blockquotes and list items glued onto adjacent block HTML with no <br>.
    parts = _unwrap_heading_list_in_li(parts)
    parts = _split_glued_blockquotes(parts)
    parts = _split_glued_list_items(parts)

    # Parse individual lines
    converted_parts: list[tuple[str, str]] = []
    for content, kind in parts:
        if kind == "text":
            converted_parts.append(_convert_line(content))
        else:
            converted_parts.append((content, kind))

    # Group consecutive list items and blockquote lines.
    grouped = _assemble(converted_parts, _depth=_depth)

    # Clean up redundant spacings (e.g. <br> after block elements).
    output = _clean_spacings(grouped)
    result = "".join(output)

    # Upgrade any old unstyled HTML tables.
    result = _upgrade_existing_tables(result)

    # Upgrade any old unstyled HTML code blocks.
    result = _upgrade_existing_code_blocks(result)

    # Repair stray structural <div> tags left inside <pre> by older passes.
    result = _clean_stray_div_tags_in_pre(result)

    # Upgrade any old unstyled HTML blockquotes.
    result = _upgrade_existing_blockquotes(result)

    # Byte-identical guarantee.
    if result == html:
        return html
    return result


def _assemble(parts: list[tuple[str, str]], _depth: int = 0) -> list[tuple[str, str]]:
    """Assemble converted parts, wrapping consecutive list/blockquote items.

    Consecutive 'ul' items → <ul>…</ul>, 'ol' → <ol>…</ol>,
    'bq' → <blockquote>…</blockquote>.
    <br> delimiters between same-type items are absorbed into the group;
    <br> delimiters at group boundaries are kept.
    """
    output: list[tuple[str, str]] = []
    i = 0
    n = len(parts)

    while i < n:
        text, kind = parts[i]

        if kind in ("ul", "ol"):
            # Collect consecutive list items of the same type, skipping <br> between them.
            tag = kind
            items: list[str] = [text]
            j = i + 1
            while j < n:
                t2, k2 = parts[j]
                if k2 == "br":
                    # Look ahead: if next non-br is same list type, skip this <br>.
                    peek = j + 1
                    if peek < n and parts[peek][1] == tag:
                        j += 1  # skip the <br>
                        continue
                    else:
                        break
                elif k2 == tag:
                    items.append(t2)
                    j += 1
                else:
                    break
            wrapper = "ul" if tag == "ul" else "ol"
            output.append((f"<{wrapper}>{''.join(items)}</{wrapper}>", tag))
            i = j

        elif kind == "bq":
            # Collect consecutive blockquote lines, turning <br> between them
            # back into <br> inside the blockquote.
            lines: list[str] = [text]
            j = i + 1
            while j < n:
                t2, k2 = parts[j]
                if k2 == "br":
                    peek = j + 1
                    if peek < n and parts[peek][1] == "bq":
                        lines.append("<br>")
                        j += 1  # skip the <br> part
                        continue
                    else:
                        break
                elif k2 == "bq":
                    lines.append(t2)
                    j += 1
                else:
                    break
            style = (
                'style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; '
                'background-color: rgba(150, 150, 150, 0.08);"'
            )
            inner_html = "".join(lines)
            if _depth < _MAX_BQ_DEPTH:
                inner_html = _convert_markdown_field(inner_html, _depth=_depth + 1)
            output.append((f"<blockquote {style}>{inner_html}</blockquote>", "bq"))
            i = j

        else:
            output.append((text, kind))
            i += 1

    return output
