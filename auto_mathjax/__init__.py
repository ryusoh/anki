# Auto MathJax Inline Button — Anki Editor Addon
# Scans the current field for $...$ patterns on the same line
# and converts them to Anki's native MathJax inline format \(...\).
#
# How it works:
#   1. Button click triggers Python handler
#   2. Python reads the raw HTML of the current field
#   3. Splits into logical lines (by <br>, <div>, </p>, \n)
#   4. On each line, finds $...$ pairs via regex
#   5. Validates each match (not numeric-only, not empty, not prose —
#      stock cashtags like "$INTC ... $SOI" and "$$" as money slang
#      regex-match as pairs but must never convert)
#   6. Replaces $content$ with \(content\)
#   7. Lines that are entirely bare LaTeX (e.g. \frac{...} with no $ at all)
#      are wrapped whole in \[...\] display math; bare LaTeX fragments
#      embedded in a prose line are wrapped inline in \(...\); the interior
#      of an existing multi-line \[...\] block is left untouched
#   8. Writes the modified HTML back and reloads the field

import os
import re

from aqt import gui_hooks
from aqt.editor import Editor
from aqt.utils import tooltip
from bs4 import BeautifulSoup

ADDON_DIR = os.path.dirname(__file__)
ICON_PATH = os.path.join(ADDON_DIR, "icon.png")

# Regex to split HTML into logical lines.
# We split on <br>, <div>, <p>, and other structural block/table tags,
# or literal newlines, but PRESERVE the delimiters so we can reassemble exactly.
# MathJax formulas do not span across these structural boundaries.
LINE_SPLIT_RE = re.compile(
    r"(<br\s*/?>|</?(?:div|p|table|tbody|thead|tfoot|tr|td|th|ul|ol|li|blockquote|h[1-6])[^>]*>|\n)",
    re.IGNORECASE,
)

# Combined regex: match $$...$$ (block) FIRST, then $...$ (inline).
# - Group 1: block math content (between $$...$$)
# - Group 2: inline math content (between $...$)
# The $$...$$ alternative comes first so it takes priority.
DOLLAR_PAIR_RE = re.compile(r"(?<!\\)\$\$([^$]+?)\$\$|(?<!\\)\$([^$\n]+?)\$")

# Patterns indicating content is already MathJax-wrapped
ALREADY_MATHJAX_RE = re.compile(r"(?<!\\)(?:\\\\)*\\[\(\[]|<anki-mathjax", re.IGNORECASE)

# Whitelisted LaTeX commands that mark a line as bare LaTeX. A generic
# \[a-zA-Z]+ would false-positive on Windows paths like C:\Users\name.
BARE_LATEX_COMMAND_RE = re.compile(
    r"\\(?:"
    r"frac|dfrac|tfrac|text|times|sqrt|sum|prod|int|cdot|circ|odot|otimes|oplus|ominus|oslash|circledast|pm|mp|div(?:isionsymbol)?|"
    r"oiiint|oiint|oint|"
    r"leq?|geq?|neq|approx|equiv|propto|mid|parallel|infty|log|ln|exp|sin|cos|tan|sinh|cosh|tanh|coth|sech|csch|lim|min|max|inf|sup|argmin|argmax|"
    r"partial|nabla|to|rightarrow|Rightarrow|leftarrow|leftrightarrow|Leftrightarrow|mapsto|left|right|over|hat|bar|vec|"
    r"dim|vert|langle|rangle|subset(?:eq)?|supset(?:eq)?|in|ni|notin|ll|gg|"
    r"lt|gt|sim|cong|simeq|perp|angle|"
    r"mathbb|mathrm|mathbf|mathit|mathcal|operatorname|"
    r"alpha|beta|gamma|Gamma|delta|Delta|epsilon|varepsilon|zeta|eta|theta|Theta|vartheta|iota|kappa|"
    r"lambdabar|lambda|Lambda|mu|nu|xi|Xi|pi|Pi|varpi|rho|varrho|sigma|Sigma|varsigma|tau|upsilon|Upsilon|"
    r"phi|Phi|varphi|chi|psi|Psi|omega|Omega|aleph|"
    r"%"
    r")(?![a-zA-Z])"
)

CODE_TAG_RE = re.compile(r"<code>(.*?)</code>", re.IGNORECASE | re.DOTALL)

# \text-like groups whose braces hold prose, not math — their contents must
# not count against the "leftover prose" check below.
TEXT_GROUP_RE = re.compile(r"\\(?:text|textbf|textit|mathrm|mathbf|operatorname)\s*\{[^{}]*\}")

# Text-mode groups whose contents Anki's MathJax emits verbatim: Anki disables
# the `textmacros` extension, so `\text{C4\_mine}` prints a visible backslash
# instead of an underscore.  The group is split at each `\_` so the underscore
# is parsed in math mode, which renders the same with or without textmacros.
TEXT_MODE_GROUP_RE = re.compile(
    r"\\(textnormal|textsf|texttt|textbf|textit|text|mbox)\s*\{([^{}]*)\}"
)

# \begin{...} / \end{...} groups whose braces hold an environment name
# (pmatrix, bmatrix, cases, ...) — a marker of math, not prose.
ENV_GROUP_RE = re.compile(r"\\(?:begin|end)\s*\{[^{}]*\}")

# Subscript and superscript groups whose braces hold multi-letter indices or
# labels (e.g. ^{abc} in Lie algebra structure constants, _{max}, _{abcd}).
# These are mathematical indices, not prose, and must not count against the
# short-word variable check.
SUB_SUPER_GROUP_RE = re.compile(r"[_^]\s*\{(?:[^{}]|\{[^{}]*\})*\}")

# Any \command token (for replacing with a single-letter placeholder when
# measuring leftover prose without orphaning adjacent ^/_ operators)
ANY_LATEX_COMMAND_RE = re.compile(r"\\[a-zA-Z]+")

# CJK ideographs, kana, and fullwidth punctuation. Natural-language text in
# these scripts never appears inside a formula (outside \text{...} groups),
# so it marks $-pair content or a bare line as prose.
CJK_RE = re.compile("[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]")

# A '*' immediately after ^ or _ that the rich-text editor turned into italic
# markup (c_1^*, c_2^* → c_1^<i>, c_2^</i>). Inside a $ pair such tags are
# restored to '*' before the math-content check — real prose markup (an <i>
# not abutting ^/_) still disqualifies the pair.
ITALIC_STAR_RE = re.compile(r"([\^_])</?(?:i|em)>", re.IGNORECASE)

HTML_TAG_RE = re.compile(r"<[^>]+>")

# MathJax open/close delimiters, for tracking a \[...\] (or \(...\)) block
# that spans multiple logical lines: everything until the closer is already
# math and must not be touched.
MATH_DELIM_RE = re.compile(r"(?<!\\)(?:\\\\)*\\([\[\]()])")
_MATH_CLOSER = {"[": "]", "(": ")"}

# A "math run" embedded in a prose line: one or more \command tokens (brace
# arguments, nesting depth <= 2, or attached subscripts/superscripts) linked
# by numbers/operators/whitespace. Letters are deliberately excluded from the
# filler so prose words never get pulled into a run, and <, >, & break a run
# so HTML tags/entities stay out.
_EMBEDDED_TOKEN = (
    r"\\[a-zA-Z]+(?:[_^]\s*(?:\{(?:[^{}<>&]|\{[^{}<>&]*\})*\}|\\[a-zA-Z]+|[a-zA-Z0-9])"
    r"|\s*\{(?:[^{}<>&]|\{[^{}<>&]*\})*\})*"
)
_EMBEDDED_FILLER = r"[0-9\s=+\-*/^_().,%]"
EMBEDDED_RUN_RE = re.compile(
    _EMBEDDED_FILLER + r"*(?:" + _EMBEDDED_TOKEN + _EMBEDDED_FILLER + r"*)+"
)

# Standalone integral symbols: self-contained glyphs that take no operand
# and never appear in prose as anything but LaTeX. Safe to wrap even in CJK
# lines (where embedded-run wrapping is skipped) and even without a braced
# or numeric operand. The \b keeps operand-taking uses like \oint_C out.
STANDALONE_SYMBOL_RE = re.compile(r"\\(?:oiiint|oiint|oint)\b")

# Standalone Greek letters and math symbols that can appear as single-token
# variables or operators in CJK prose without operands or braces.
STANDALONE_MATH_SYMBOL_RE = re.compile(
    r"\\(?:"
    r"alpha|beta|gamma|Gamma|delta|Delta|epsilon|varepsilon|zeta|eta|theta|Theta|vartheta|iota|kappa|"
    r"lambdabar|lambda|Lambda|mu|nu|xi|Xi|pi|Pi|varpi|rho|varrho|sigma|Sigma|varsigma|tau|upsilon|Upsilon|"
    r"phi|Phi|varphi|chi|psi|Psi|omega|Omega|aleph|"
    r"infty|nabla|partial|"
    r"lt|gt|le|ge|leq|geq|neq|approx|equiv|propto|sim|cong|simeq|ll|gg|"
    r"subset(?:eq)?|supset(?:eq)?|in|ni|notin|mid|parallel|perp|"
    r"to|rightarrow|Rightarrow|leftarrow|leftrightarrow|Leftrightarrow|mapsto|pm|mp|cdot|times|div|circ|odot|otimes|oplus|ominus|oslash|circledast|angle"
    r")\b"
)

# Standalone math symbols followed by a hyphenated word (e.g. \epsilon-greedy, \alpha-decay)
HYPHENATED_SYMBOL_RE = re.compile(
    r"^(" + STANDALONE_MATH_SYMBOL_RE.pattern + r")-([a-zA-Z][a-zA-Z0-9_-]*)$"
)


def _is_standalone_math_symbol(token):
    r"""STANDALONE_MATH_SYMBOL_RE.fullmatch, tolerating one leading +/- sign —
    -\pi / +\pi are still standalone symbols (note 1792128580851)."""
    return bool(STANDALONE_MATH_SYMBOL_RE.fullmatch(token.lstrip("+-")))


# Core pattern and regex for a math variable with sub/superscripts (e.g. r_t, s_t, x_i, c_1, x^2, \mu_i, W_{ij}, G^{(i+1)T}).
MATH_VAR_SUB_SUPER_CORE = (
    r"(?:" + STANDALONE_MATH_SYMBOL_RE.pattern.removesuffix(r"\b") + r"|[a-zA-Z]"
    r")"
    r"(?:"
    r"[_^]\s*\{(?:[^{}]|\{[^{}]*\})*\}"
    r"|[_^][a-zA-Z0-9]"
    r"|[_^]\\[a-zA-Z]+"
    r"|\^[*†\'\"]"
    r")+"
)
MATH_VAR_SUB_SUPER_RE = re.compile(
    r"(?<![a-zA-Z0-9_])" + MATH_VAR_SUB_SUPER_CORE + r"(?![a-zA-Z0-9_])"
)

# Leading and trailing whitespace / HTML non-breaking spaces to trim off
# embedded math runs before inspection and wrapping.
_LEAD_TRIM_RE = re.compile(r"^(?:\s|&nbsp;)+")
_TRAIL_TRIM_RE = re.compile(r"(?:\s|&nbsp;)+$")

# Characters trimmed off the ends of a math run before wrapping: sentence
# punctuation and a leading/trailing "=" that reads as prose glue
# (e.g. "<b>Quick Ratio</b> = \frac{...}").
_RUN_TRIM_CHARS = ".,;:= \t"

# Definition terms at the start of a logical line preceding a colon (e.g.
# "q(\vartheta)：识别密度" or "<b>p(s, \vartheta)</b>: Generative Model").
# Captures optional leading bullets/numbers/spacing, optional inline formatting
# tags (<b>, <strong>, etc.), the term content, and the terminating colon.
DEF_TERM_RE = re.compile(
    r"^(?P<lead>(?:[\s*•\-]|&nbsp;|\(\d+\)\s*|\d+[.)]\s*)*)"
    r"(?P<open_tag><(?P<tag>strong|b|em|i)[^>]*>)?"
    r"(?P<term>[^<>:：\n\r]+?)"
    r"(?:(?P<colon_in>\s*[:：])\s*</(?P=tag)>|"
    r"(?:</(?P=tag)>)?(?P<colon_out>\s*[:：]))"
    r"(?P<rest>.*)$",
    re.DOTALL,
)

# Characters/operators indicating mathematical structure in an embedded run.
# "=" covers equation-shaped formulas of bare commands (\theta = \pi); the
# function commands take operands directly (\cos\theta) with no braces.
HAS_STRUCTURE_RE = re.compile(
    r"[{0-9_^(=]|\s[+\-*/]\s|\\(?:to|rightarrow|Rightarrow|ge|geq|le|leq|mid|parallel|frac|dfrac|sqrt|sum|prod|cdot|times|"
    r"subset(?:eq)?|supset(?:eq)?|in|ni|notin|"
    r"lt|gt|ll|gg|sim|cong|simeq|perp|angle|neq|approx|equiv|propto|pm|mp|div|circ|"
    r"sin|cos|tan|sinh|cosh|tanh|coth|sech|csch|log|ln|exp|lim)"
)

# Integral commands that only have sub/superscript bounds or operands and lack
# integrands/differentials in prose (e.g. \oint_C, \int_a^b) — not wrapped alone.
INCOMPLETE_INTEGRAL_RE = re.compile(
    r"^\\(?:oiiint|oiint|oint|iiint|iint|int)(?:[_^][a-zA-Z0-9]|[_^]\s*\{[^{}]*\})*$"
)


# Regex to split non-CJK text runs out of CJK prose lines, keeping \text{...}
# groups (which may hold CJK labels) intact inside the surrounding math run.
_NON_CJK_CHAR = (
    r"[^<>\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef"
    r"，。、：；！？“”‘’（）《》〈〉【】]"
)
CJK_RUN_SPLIT_RE = re.compile(r"((?:" + TEXT_GROUP_RE.pattern + r"|" + _NON_CJK_CHAR + r")+)")


# Custom macro definitions for commands MathJax doesn't know natively.
# Each key is a command name (without backslash); the value is the TeX
# replacement body.  When a converted field contains one of these commands,
# a hidden preamble block (\def\cmd{body}) is prepended so MathJax learns
# it before encountering the usage.
CUSTOM_MACROS = {
    "lambdabar": r"\unicode{x019B}",
    "Gr": r"\operatorname{Gr}",
    # esint closed integrals — Anki's bundled MathJax has no esint
    # extension, so \oiint / \oiiint render as red "undefined control
    # sequence" errors. Emulate the glyphs by drawing the integral first and
    # overlaying a centered circle with \mathrlap. The kerns differ because
    # \iint and \iiint have different widths.
    "oiint": r"\mathop{\iint\mathrlap{\mkern-25mu\bigcirc}}",
    "oiiint": r"\mathop{\iiint\mathrlap{\mkern-30mu\bigcirc}}",
}

# Matches <anki-mathjax ...>content</anki-mathjax> blocks (inline and display)
ANKI_MATHJAX_RE = re.compile(
    r"(<anki-mathjax[^>]*>)(.*?)(</anki-mathjax>)", re.DOTALL | re.IGNORECASE
)

# Matches \[...\] and \(...\) MathJax delimiter blocks
MATHJAX_DELIM_RE = re.compile(r"(\\\[)(.*?)(\\\])|(\\\()(.*?)(\\\))", re.DOTALL)

# Matches self-contained MathJax blocks on a line (<anki-mathjax>, \[...\], \(...\))
EXISTING_MATHJAX_BLOCK_RE = re.compile(
    r"(<anki-mathjax[^>]*>.*?</anki-mathjax>|\\\[.*?\\\]|\\\(.*?\\\))",
    re.DOTALL | re.IGNORECASE,
)


def _is_purely_numeric(s):
    """Check if the text content (tags stripped) is purely numeric/currency-like.

    Returns True for things like '100', '5.99', '1,000', '50.00' — common
    dollar-amount patterns that should NOT be converted to MathJax.
    """
    # Strip any HTML tags to get text-only
    text = re.sub(r"<[^>]+>", "", s).strip()
    # Mathematical zero is not a currency amount and must convert to MathJax
    if text in ("0", "+0", "-0"):
        return False
    # Match: optional sign, digits with optional commas/periods
    return bool(re.match(r"^[+-]?[\d,]+\.?\d*$", text))


def _is_whitespace_only(s):
    """Check if content between $ signs is only whitespace."""
    text = re.sub(r"<[^>]+>", "", s).strip()
    return len(text) == 0


def _decode_entities(s):
    return s.replace("&nbsp;", " ").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def _looks_like_cjk_math_formula(text):
    """Check if a $-pair with CJK text is a mathematical equation/formula."""
    if re.search(r"[，。！？；“”‘’《》〈〉【】\n\r\u3040-\u309f]", text):
        return False
    if (
        text.count("(") != text.count(")")
        or text.count("{") != text.count("}")
        or text.count("[") != text.count("]")
    ):
        return False
    core = text.strip()
    if not core or core[0] in "=+*/^_:,;" or core[-1] in "=+*/^_:,;":
        return False
    if re.fullmatch(
        r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)\s*[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+", core
    ):
        return True
    # Outside \text{} groups or LaTeX commands, words should not be English prose
    if any(len(word) > 2 for word in re.findall(r"[a-zA-Z]+", text)):
        return False
    # A sub/superscript with an operand (S_{输出, 输入}, V_输入) is math
    # notation even with no relation or operator — the CJK is a label.
    if re.search(r"[_^]\s*(?:\{|\w)", text):
        return True
    has_rel = bool(re.search(r"[=<>~≈≠≤≥]|\\(?:approx|sim|le|ge|leq|geq|neq|equiv|propto)", text))
    has_op = bool(re.search(r"[+\-*/^]", text))
    has_num = bool(re.search(r"[0-9]", text))
    has_var = bool(re.search(r"[a-zA-Z]", text))

    if has_rel and (has_op or has_num or has_var):
        return True
    if has_op and (has_num or (text.count("(") >= 1 and text.count(")") >= 1)):
        return True
    return False


def _looks_like_math_content(inner):
    """Decide whether the content of a $...$/$$...$$ pair plausibly is math.

    Stock cashtags ($INTC ... $SOI), $$ as slang for money, and prose
    between two currency amounts all regex-match as pairs. A formula never
    spans HTML tags, never contains CJK prose (outside \\text{...} groups or
    equations with relations/operators), and its words are short variable
    names — unless an explicit \\command marks it as LaTeX. A single word
    with no whitespace ($math$) still counts as a variable name.
    """
    if HTML_TAG_RE.search(inner):
        return False
    text = _decode_entities(inner)
    if BARE_LATEX_COMMAND_RE.search(text) or ENV_GROUP_RE.search(text):
        return True
    stripped = TEXT_GROUP_RE.sub(" x ", text)
    stripped = ANY_LATEX_COMMAND_RE.sub(" x ", stripped)
    if CJK_RE.search(stripped):
        if _looks_like_cjk_math_formula(stripped):
            return True
        return False
    # A dangling superscript/subscript operator (^/_) with no operand is not
    # valid LaTeX; MathJax renders it as a red-on-yellow error. Standalone
    # superscript markers (e.g. ^*, ^†, ^') are valid notation in prose.
    core = stripped.strip()
    if re.fullmatch(r'\^[*†\'"]', core):
        return True
    if core and (core[0] in "^_" or core[-1] in "^_"):
        return False
    has_math_op = bool(re.search(r"[=+*^_<>]", stripped))
    stripped = SUB_SUPER_GROUP_RE.sub(" ", stripped)
    if re.fullmatch(r"[a-zA-Z]+", text):
        return True
    max_len = 3 if has_math_op else 2
    return all(len(word) <= max_len for word in re.findall(r"[a-zA-Z]+", stripped))


def _track_math_state(open_delim, segment):
    """Advance the open-MathJax-delimiter state ('[', '(' or None) across
    one logical line, so multi-line \\[...\\] blocks are recognized."""
    for m in MATH_DELIM_RE.finditer(segment):
        tok = m.group(1)
        if open_delim is None:
            if tok in _MATH_CLOSER:
                open_delim = tok
        elif tok == _MATH_CLOSER[open_delim]:
            open_delim = None
    return open_delim


def _looks_like_bare_latex(segment):
    """Decide whether a logical line is a bare LaTeX formula (no $ delimiters).

    True only when the line contains a whitelisted LaTeX command, has no $
    or HTML tags, and — once \\text{...} groups and \\commands are stripped —
    nothing prose-like remains (only short variable names like PV, r, n).
    """
    text = segment.replace("&nbsp;", " ")
    if "$" in text or "<" in text or ALREADY_MATHJAX_RE.search(text):
        return False
    if not BARE_LATEX_COMMAND_RE.search(text):
        return False
    stripped = TEXT_GROUP_RE.sub(" ", text)
    stripped = ANY_LATEX_COMMAND_RE.sub(" ", stripped)
    if CJK_RE.search(stripped):
        return False
    stripped = SUB_SUPER_GROUP_RE.sub(" ", stripped)
    return all(len(word) <= 2 for word in re.findall(r"[a-zA-Z]+", stripped))


def _convert_code_latex(segment):
    """Convert <code>...</code> blocks containing whitelisted LaTeX commands to \\(...\\)."""

    def repl(m):
        inner = m.group(1)
        if BARE_LATEX_COMMAND_RE.search(inner) and not CJK_RE.search(inner):
            core = inner.strip()
            return "\\(" + core + "\\)"
        return m.group(0)

    return CODE_TAG_RE.sub(repl, segment)


def _convert_def_term(segment):
    """Extract and wrap a bare-LaTeX definition term preceding a colon at line start."""
    m = DEF_TERM_RE.match(segment)
    if not m:
        return None
    lead = m.group("lead") or ""
    open_tag = m.group("open_tag") or ""
    tag = m.group("tag")
    term = m.group("term").strip()
    colon = m.group("colon_in") or m.group("colon_out")
    rest = m.group("rest")

    if "\\displaystyle" in term or ALREADY_MATHJAX_RE.search(term):
        return None
    has_cmd = bool(BARE_LATEX_COMMAND_RE.search(term))
    has_var = bool(MATH_VAR_SUB_SUPER_RE.fullmatch(term))
    if not (has_cmd or has_var) or CJK_RE.search(term):
        return None
    if (
        term.count("(") != term.count(")")
        or term.count("{") != term.count("}")
        or term.count("[") != term.count("]")
    ):
        return None

    stripped = TEXT_GROUP_RE.sub(" ", term)
    stripped = ANY_LATEX_COMMAND_RE.sub(" ", stripped)
    stripped = SUB_SUPER_GROUP_RE.sub(" ", stripped)
    words = re.findall(r"[a-zA-Z]+", stripped)
    if not all(len(w) <= 3 for w in words):
        return None

    if open_tag:
        if m.group("colon_in"):
            prefix = f"{lead}{open_tag}\\({term}\\){colon}</{tag}>"
        else:
            prefix = f"{lead}{open_tag}\\({term}\\)</{tag}>{colon}"
    else:
        prefix = f"{lead}\\({term}\\){colon}"

    return prefix, rest


def _is_self_contained_math(core):
    """Decide whether an embedded run in CJK prose is self-contained math."""
    if STANDALONE_MATH_SYMBOL_RE.fullmatch(core) or MATH_VAR_SUB_SUPER_RE.fullmatch(core):
        return True
    has_cmd = bool(BARE_LATEX_COMMAND_RE.search(core))
    has_sub_sup = bool(SUB_SUPER_GROUP_RE.search(core)) or bool(MATH_VAR_SUB_SUPER_RE.search(core))
    if not (has_cmd or has_sub_sup):
        return False
    if INCOMPLETE_INTEGRAL_RE.fullmatch(core):
        return False
    if CJK_RE.search(TEXT_GROUP_RE.sub(" ", core)):
        return False
    has_rel_entity = "&lt;" in core or "&gt;" in core
    sanitized = core.replace("&lt;", " ").replace("&gt;", " ")
    if re.search(r"[<>&;]", sanitized):
        return False
    if (
        core.count("(") != core.count(")")
        or core.count("{") != core.count("}")
        or core.count("[") != core.count("]")
    ):
        return False
    if not (HAS_STRUCTURE_RE.search(core) or has_sub_sup or has_rel_entity):
        return False
    stripped = TEXT_GROUP_RE.sub(" ", sanitized)
    stripped = ANY_LATEX_COMMAND_RE.sub(" ", stripped)
    stripped = SUB_SUPER_GROUP_RE.sub(" ", stripped)
    words = re.findall(r"[a-zA-Z]+", stripped)
    if not all(len(w) <= 3 for w in words):
        return False
    return True


def _followed_by_ascii_letter(m, core):
    """True if the first non-space character after core is an ASCII letter —
    the symbol is the first factor of a product (\rho g), not a standalone
    mention, and must not be wrapped alone. Looks past the regex match too:
    the run match stops at letters, so a product's second factor sits right
    after the match in the segment."""
    run = m.group(0)
    tail = (run[run.find(core) + len(core) :] + m.string[m.end() :]).lstrip()
    return bool(tail) and tail[0].isascii() and tail[0].isalpha()


# Bare matrix/cases environments pasted into prose with no \(…\) / \[…\]
# wrapper (note 1792129714645): the embedded-run tokenizer excludes <>& so it
# can never see a body with &amp; column separators, and the environment name
# is too long for the short-word guard. A complete \begin{env}…\end{env} span
# outside existing math blocks, with no raw CJK and no HTML tags in its body,
# is wrapped wholesale in \(…\).
BARE_ENV_WRAP_RE = re.compile(
    r"\\begin\{(?P<env>pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|smallmatrix|matrix|cases)\}"
    r"(?P<body>(?:(?!\\end\{(?P=env)\}|<|>)[\s\S])*?)"
    r"\\end\{(?P=env)\}"
)


def _wrap_bare_environments(segment):
    r"""Wrap a complete bare \begin{env}…\end{env} span (outside existing
    math blocks) in \(...\)."""

    def repl(m):
        if CJK_RE.search(m.group("body")):
            return m.group(0)
        return "\\(" + m.group(0) + "\\)"

    parts = []
    for piece in EXISTING_MATHJAX_BLOCK_RE.split(segment):
        if piece and not EXISTING_MATHJAX_BLOCK_RE.fullmatch(piece):
            parts.append(BARE_ENV_WRAP_RE.sub(repl, piece))
        else:
            parts.append(piece)
    return "".join(parts)


def _wrap_greek_products(segment):
    r"""Wrap a Greek-letter times single-letter-variable product (\sigma r)
    whole in \(...\), outside existing math blocks.

    The letter tail must be exactly one letter not followed by another
    letter, digit, sub/superscript, or underscore — \sigma random is prose,
    \sigma r^2 would need the exponent inside the product.
    """
    product_re = re.compile(
        r"(?<![\\a-zA-Z])(" + STANDALONE_MATH_SYMBOL_RE.pattern + r")\s+([a-zA-Z])(?![a-zA-Z0-9_^])"
    )

    def repl(m):
        return "\\(" + m.group(0) + "\\)"

    parts = []
    for piece in EXISTING_MATHJAX_BLOCK_RE.split(segment):
        if piece and not EXISTING_MATHJAX_BLOCK_RE.fullmatch(piece):
            parts.append(product_re.sub(repl, piece))
        else:
            parts.append(piece)
    return "".join(parts)


def _wrap_cjk_prose_math(segment):
    """Wrap self-contained bare LaTeX formulas embedded in CJK prose."""

    def repl(m):
        raw = m.group(1)
        lead_m = _LEAD_TRIM_RE.match(raw)
        lead = lead_m.group(0) if lead_m else ""
        rest = raw[len(lead) :]
        trail_m = _TRAIL_TRIM_RE.search(rest)
        trail = trail_m.group(0) if trail_m else ""
        core = rest[: len(rest) - len(trail)] if trail else rest

        if not core:
            return raw
        if (core.startswith(r"\(") and core.endswith(r"\)")) or (
            core.startswith(r"\[") and core.endswith(r"\]")
        ):
            return raw
        if _is_self_contained_math(core):
            return lead + r"\(" + core + r"\)" + trail
        hyphen_m = HYPHENATED_SYMBOL_RE.match(core)
        if hyphen_m:
            return lead + r"\(" + hyphen_m.group(1) + r"\)-" + hyphen_m.group(2) + trail
        # Fallback: the run mixes math with a prose label (e.g. an English
        # gloss like "（\mathbb{Z}_2 Non-trivial）" — "trivial" fails the
        # short-word guard above). Wrap only the embedded math tokens,
        # leaving the label as prose; existing \(...\) blocks from a prior
        # pass are left untouched so re-runs stay idempotent.
        if re.search(r"[<>&;]", core):
            return raw

        def sub(m):
            run = m.group(0)
            if not BARE_LATEX_COMMAND_RE.search(run):
                return run
            c = run.strip(_RUN_TRIM_CHARS)
            if not c:
                return run
            # Operand-taking integrals (\oint_C) stay bare by design, and
            # structure-less standalone integral symbols (\oint) are wrapped
            # by the STANDALONE_SYMBOL_RE pass below — wrapping them here
            # would double-wrap. Structure-less standalone math symbols
            # (\nu, \pi, signed -\pi / +\pi) wrap here unless followed by a
            # letter, where they are the first factor of a product (\rho g).
            if INCOMPLETE_INTEGRAL_RE.fullmatch(c):
                return run
            if c.count("(") != c.count(")") or c.count("{") != c.count("}"):
                return run
            if not re.search(r"[{0-9_^=]", c) and (
                not _is_standalone_math_symbol(c)
                or (c == c.lstrip("+-") and _followed_by_ascii_letter(m, c))
            ):
                return run
            start = run.find(c)
            return run[:start] + "\\(" + c + "\\)" + run[start + len(c) :]

        pieces = EXISTING_MATHJAX_BLOCK_RE.split(core)
        wrapped = "".join(
            p if not p or EXISTING_MATHJAX_BLOCK_RE.fullmatch(p) else EMBEDDED_RUN_RE.sub(sub, p)
            for p in pieces
        )
        if wrapped == core:
            return raw
        return lead + wrapped + trail

    res = CJK_RUN_SPLIT_RE.sub(repl, segment)
    res = _wrap_greek_products(res)
    return STANDALONE_SYMBOL_RE.sub(r"\\(\g<0>\\)", res)


def _wrap_embedded_latex_core(segment):
    segment = _wrap_bare_environments(segment)
    def_res = _convert_def_term(segment)
    if def_res is not None:
        prefix, rest = def_res
        if CJK_RE.search(TEXT_GROUP_RE.sub(" ", rest)):
            return prefix + _wrap_cjk_prose_math(rest)
        return prefix + _wrap_embedded_latex_core(rest)

    # A CJK prose line: wrap embedded self-contained math and standalone integral symbols.
    if CJK_RE.search(TEXT_GROUP_RE.sub(" ", segment)):
        return _wrap_cjk_prose_math(segment)

    # {\displaystyle ...} marks LaTeX source pasted from Wikipedia/MathML —
    # it renders via its own <img>/<math> fallback; wrapping fragments of
    # it (e.g. just "(\log" out of O(\log N)) mangles the source.
    if "\\displaystyle" in segment:
        return segment

    def repl(m):
        run = m.group(0)
        if not BARE_LATEX_COMMAND_RE.search(run):
            return run
        core = run.strip(_RUN_TRIM_CHARS)
        if not core:
            return run
        # A bare \command with no braced, subscript/superscript, numeric, or
        # equation operand (Wikipedia's {\displaystyle O(\log N)} pastes) is
        # not a self-contained formula — unless it is a standalone integral
        # symbol (\oint & friends) or a standalone math symbol (\nu, \pi,
        # including a signed -\pi / +\pi).
        if (
            not re.search(r"[{0-9_^=]", core)
            and not STANDALONE_SYMBOL_RE.fullmatch(core)
            and (
                not _is_standalone_math_symbol(core)
                or (core == core.lstrip("+-") and _followed_by_ascii_letter(m, core))
            )
        ):
            return run
        start = run.find(core)
        return run[:start] + "\\(" + core + "\\)" + run[start + len(core) :]

    return EMBEDDED_RUN_RE.sub(repl, segment)


def _wrap_embedded_latex(segment):
    """Wrap bare-LaTeX fragments inside a prose/HTML line in \\(...\\).

    Used when a line mixes prose (or inline tags) with LaTeX, e.g.
    "<b>Quick Ratio</b> = \\frac{100,000}{60,000} = 1.67". Only runs
    containing a whitelisted command are wrapped; surrounding prose,
    tags and entities are untouched.
    """
    segment = _convert_code_latex(segment)
    if not EXISTING_MATHJAX_BLOCK_RE.search(segment):
        return _wrap_embedded_latex_core(segment)

    parts = []
    for piece in EXISTING_MATHJAX_BLOCK_RE.split(segment):
        if piece and not EXISTING_MATHJAX_BLOCK_RE.fullmatch(piece):
            parts.append(_wrap_embedded_latex_core(piece))
        else:
            parts.append(piece)
    return "".join(parts)


def _inject_macro_defs(html_str):
    """Prepend hidden \\\\def preambles for custom macros found in *html_str*.

    Scans for commands listed in CUSTOM_MACROS.  For each one found whose
    \\\\def is not already present, a ``\\\\(\\\\def\\\\cmd{body}\\\\)`` preamble is
    prepended (invisible — MathJax processes it but renders nothing).

    Idempotent: re-running on output that already has the preamble is safe.
    """
    if not CUSTOM_MACROS:
        return html_str

    defs_needed = []
    for cmd, body in CUSTOM_MACROS.items():
        cmd_token = "\\" + cmd  # e.g. \lambdabar  (1 backslash)
        def_token = "\\def\\" + cmd  # e.g. \def\lambdabar
        # Command is used somewhere in the field, and not already defined
        if cmd_token in html_str and def_token not in html_str:
            defs_needed.append(f"\\def\\{cmd}{{{body}}}")

    if not defs_needed:
        return html_str

    preamble = "\\(" + " ".join(defs_needed) + "\\)"
    return preamble + html_str


def _fix_unbalanced_braces(content):
    """Fix unbalanced braces in a LaTeX string.

    Scans left-to-right tracking brace depth.  A ``}`` that would push
    depth below zero is silently dropped (extra closing brace typo).
    After the scan, any remaining unclosed ``{`` are closed by appending
    ``}`` characters.  Escaped braces (``\\{`` / ``\\}``) are treated as
    literal display characters and do not affect depth.
    """
    result = []
    depth = 0
    i = 0
    while i < len(content):
        ch = content[i]
        # Escaped brace — literal, not grouping
        if ch == "\\" and i + 1 < len(content) and content[i + 1] in "{}":
            result.append(content[i : i + 2])
            i += 2
            continue
        if ch == "{":
            depth += 1
            result.append(ch)
        elif ch == "}":
            if depth > 0:
                depth -= 1
                result.append(ch)
            # else: skip this extra }
        else:
            result.append(ch)
        i += 1
    # Append missing closing braces
    result.extend("}" * depth)
    return "".join(result)


def _fix_mathjax_braces(html_str):
    """Fix unbalanced braces inside all MathJax blocks in *html_str*.

    Covers ``<anki-mathjax>``, ``\\[...\\]``, and ``\\(...\\)`` blocks.
    Content outside math delimiters is untouched.
    """

    def _fix_anki(m):
        fixed = _fix_unbalanced_braces(m.group(2))
        return m.group(1) + fixed + m.group(3)

    def _fix_delim(m):
        if m.group(1) is not None:
            opener, content, closer = m.group(1), m.group(2), m.group(3)
        else:
            opener, content, closer = m.group(4), m.group(5), m.group(6)
        return opener + _fix_unbalanced_braces(content) + closer

    html_str = ANKI_MATHJAX_RE.sub(_fix_anki, html_str)
    return MATHJAX_DELIM_RE.sub(_fix_delim, html_str)


def _clean_mathjax_nbsp(html_str):
    """Remove ``&nbsp;`` noise from inside MathJax blocks.

    Covers all three delimiter styles: ``<anki-mathjax>``, ``\\[...\\]``,
    and ``\\(...\\)``.  Handles ``&amp;nbsp;`` (double-encoded), ``&nbsp;``
    (HTML entity), and the Unicode non-breaking space U+00A0.
    Content outside math blocks is left untouched.
    """

    def _scrub_content(content):
        content = content.replace("&amp;nbsp;", "")
        content = content.replace("&nbsp;", "")
        content = content.replace("\xa0", "")
        return content.strip()

    def _scrub_anki(m):
        return m.group(1) + _scrub_content(m.group(2)) + m.group(3)

    def _scrub_delim(m):
        # Groups 1-3 for \[...\], groups 4-6 for \(...\)
        if m.group(1) is not None:
            opener, content, closer = m.group(1), m.group(2), m.group(3)
        else:
            opener, content, closer = m.group(4), m.group(5), m.group(6)
        return opener + _scrub_content(content) + closer

    html_str = ANKI_MATHJAX_RE.sub(_scrub_anki, html_str)
    return MATHJAX_DELIM_RE.sub(_scrub_delim, html_str)


def _fix_text_mode_underscores(html_str):
    """Split ``\\text{A\\_B}`` into ``\\text{A}\\_\\text{B}`` inside math.

    Anki's MathJax config disables the ``textmacros`` extension, so text-mode
    contents are emitted verbatim: ``\\text{C4\\_mine}`` renders "C4\\_mine"
    with a visible backslash.  A math-mode ``\\_`` between two text groups
    renders the underscore with or without textmacros.
    Content outside math delimiters is untouched.
    """

    def _split_content(content):
        def _split(m):
            command, body = m.group(1), m.group(2)
            if "\\_" not in body:
                return m.group(0)
            pieces = []
            for index, part in enumerate(body.split("\\_")):
                if index:
                    pieces.append("\\_")
                if part:
                    pieces.append("\\" + command + "{" + part + "}")
            return "".join(pieces)

        return TEXT_MODE_GROUP_RE.sub(_split, content)

    def _fix_anki(m):
        return m.group(1) + _split_content(m.group(2)) + m.group(3)

    def _fix_delim(m):
        # Groups 1-3 for \[...\], groups 4-6 for \(...\)
        if m.group(1) is not None:
            opener, content, closer = m.group(1), m.group(2), m.group(3)
        else:
            opener, content, closer = m.group(4), m.group(5), m.group(6)
        return opener + _split_content(content) + closer

    html_str = ANKI_MATHJAX_RE.sub(_fix_anki, html_str)
    return MATHJAX_DELIM_RE.sub(_fix_delim, html_str)


# Regex patterns to match mangled MathJax blocks where rich-text editors
# (Anki/browser) auto-italicized ^* or _* across math delimiters.
MANGLED_ANKI_WITH_LATEX_RE = re.compile(
    "(<anki-mathjax[^>]*>)"
    "((?:(?!</anki-mathjax>).)*?)"
    "(</anki-mathjax>)"
    "(?:</?(?:i|em)>)*"
    "(\\s*\\\\[a-zA-Z]+(?:\\s*\\{[^{}]*\\})*)",
    re.DOTALL | re.IGNORECASE,
)
ANKI_MATH_BLOCK_RE = re.compile(
    "(<anki-mathjax[^>]*>)((?:(?!</anki-mathjax>).)*?)(</anki-mathjax>)(?:</?(?:i|em)>)*",
    re.DOTALL | re.IGNORECASE,
)

MANGLED_DELIM_WITH_LATEX_RE = re.compile(
    "(\\\\\\[|\\\\\\()"
    "((?:(?!\\\\\\)|\\\\]).)*?)"
    "(\\\\]|\\\\\\))"
    "(?:</?(?:i|em)>)*"
    "(\\s*\\\\[a-zA-Z]+(?:\\s*\\{[^{}]*\\})*)",
    re.DOTALL,
)
DELIM_MATH_BLOCK_RE = re.compile(
    "(\\\\\\[|\\\\\\()((?:(?!\\\\\\)|\\\\]).)*?)(\\\\]|\\\\\\))(?:</?(?:i|em)>)*",
    re.DOTALL,
)

# Delimiter-shuffled \text{CJK} labels (note 1792128113147): an editing
# accident around a MathJax placeholder split \(2\text{横} + 1\text{纵}\)
# into \(2\text\){横\(+ 1\text{}\)纵}. Block 1 ends with an argument-less
# \text (always a MathJax error), block 2 holds an empty \text{}, and the
# two label texts carry the orphaned braces. Labels must contain CJK so the
# repair stays clear of legitimate prose braces.
SHUFFLED_TEXT_LABEL_RE = re.compile(
    r"\\\(([^()]*)\\text\s*\\\)"  # block 1 content ends with argument-less \text
    r"\s*\{([^{}]*[\u4e00-\u9fff][^{}]*?)"  # orphaned '{' + label 1
    r"\\\(([^()]*)\\text\s*\{\}\s*\\\)"  # block 2 with empty \text{}
    r"\s*([^{}]*[\u4e00-\u9fff][^{}]*?)\}"  # label 2 + orphaned '}'
)


def _fix_shuffled_text_labels(html_str):
    """Reassemble \text{CJK} labels whose braces/delimiters were shuffled
    out of a math block by an editing accident around a MathJax placeholder."""

    def _fix(m):
        head, label1, middle, label2 = m.groups()
        content = head.rstrip() + "\\text{%s}" % label1.strip()
        middle = middle.strip()
        if middle:
            content += " " + middle
        content += "\\text{%s}" % label2.strip()
        return "\\(" + content + "\\)"

    return SHUFFLED_TEXT_LABEL_RE.sub(_fix, html_str)


# Matrix environment split at a row separator (note 1792128248107): an
# editing accident left the \\ row break OUTSIDE the math, splitting
# \(…\begin{pmatrix} a\) \\ b \end{pmatrix} into a block with an unclosed
# environment (always a MathJax error) plus a stray tail — which may still
# be math-wrapped \(b …\) or entirely bare. Reassemble the \\ into the
# single block.
SPLIT_MATRIX_ENV_RE = re.compile(
    r"\\\((?P<head>(?:(?!\\\(|\\\)).)*?\\begin\{(?P<env>pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|smallmatrix|matrix|cases)\}"
    r"(?:(?!\\end\{(?P=env)\}|\\\(|\\\)).)*)"
    r"\\\)\s*\\\\\s*"
    r"(?:\\\()?(?P<tail>(?:(?!\\\(|\\\)).)*?\\end\{(?P=env)\})(?:\\\))?"
)


def _fix_split_matrix_env(html_str):
    """Merge a matrix environment that was split across math blocks by an
    orphaned \\ row separator back into a single math block."""

    def _fix(m):
        return "\\(" + m.group("head") + " \\\\ " + m.group("tail") + "\\)"

    return SPLIT_MATRIX_ENV_RE.sub(_fix, html_str)


# Arrow operands shuffled out of two inline blocks (note 1792128952512): an
# editing accident around a MathJax placeholder left A\(\toA 或 B\)\to\)B (or
# the same with the first closer missing: A\(\toA 或 B\to\)B — the current
# stored bytes after a manual edit) — the two blocks A\(\to\)A and B\(\to\)B
# collapsed so both right operands ended up outside, with the second arrow and
# a closer orphaned between them. The middle must be backslash-free prose with
# CJK (no LaTeX commands) so the repair stays clear of legitimate single-block
# arrow chains like \(\text{甲} \to \text{乙} \to \text{丙}\).
_ARROW_OPS = r"(?:to|rightarrow|leftarrow|mapsto|Rightarrow|Leftarrow|leftrightarrow)"
SHUFFLED_ARROW_OPERAND_RE = re.compile(
    r"\\\((?P<op>\\" + _ARROW_OPS + r")\s*"
    r"(?P<middle>(?:(?!\\\(|\\\)).)*?[\u4e00-\u9fff](?:(?!\\\(|\\\)).)*?)"
    r"\\\)\s*(?P=op)\s*\\\)"
)
SHUFFLED_ARROW_OPERAND_NOCLOSE_RE = re.compile(
    r"\\\((?P<op>\\" + _ARROW_OPS + r")\s*"
    r"(?P<middle>(?:(?!\\\(|\\\)|\\)[\s\S])*?[\u4e00-\u9fff]"
    r"(?:(?!\\\(|\\\)|\\)[\s\S])*?)"
    r"\s*(?P=op)\s*\\\)"
)


# Span junk spliced INSIDE a command or word (note 1792129049988):
# \tex[span_5](start_span)t{th} — the placeholder token sits between two
# letters, so deleting it rejoins the split token (\text{th}). Junk flanked
# by whitespace, delimiters, or brackets is different: it separates real
# formula pieces (note 1792128902298) and must stay hands-off.
SPAN_PLACEHOLDER_INLINE_RE = re.compile(
    r"(?<=[A-Za-z\u4e00-\u9fff])\[span_\d+\]\((?:start|end)_span\)(?=[A-Za-z\u4e00-\u9fff])"
)


def _strip_inline_span_placeholders(html_str):
    """Remove span-placeholder tokens spliced inside a command or word."""
    return SPAN_PLACEHOLDER_INLINE_RE.sub("", html_str)


# Junk spliced INSIDE a coherent \(…\) / \[…\] block (note 1792128077289):
# \frac{1}{T -[span_1](end_span) T_C}. Unlike the scattered TKNN shape, the
# block's delimiters are balanced — the pieces around the token are a complete
# formula, so deleting the token is a pure dejunk.
SPAN_PLACEHOLDER_ANY_RE = re.compile(r"\[span_\d+\]\((?:start|end)_span\)")


def _strip_span_placeholders_in_blocks(html_str):
    """Remove span-placeholder tokens inside existing math blocks only.

    A block whose opening delimiter is immediately followed by a span token,
    or whose closer is immediately preceded by one, has its delimiters
    stranded (the scattered TKNN shape) — hands off, same as outside blocks.
    """

    def clean(piece):
        if re.match(r"^\\[\(\[]\[?span_", piece) or re.search(
            r"\[span_\d+\]\((?:start|end)_span\)(?=\\\)|\\\])", piece
        ):
            return piece
        return SPAN_PLACEHOLDER_ANY_RE.sub("", piece)

    parts = []
    for piece in EXISTING_MATHJAX_BLOCK_RE.split(html_str):
        if piece and EXISTING_MATHJAX_BLOCK_RE.fullmatch(piece):
            parts.append(clean(piece))
        else:
            parts.append(piece)
    return "".join(parts)


# cases row separator lost in editing (note 1780026523619): a single cases
# row with exactly three cells, where the middle cell ends in a bare number,
# is two rows whose \\ vanished — 1 & i = j 0 & i \neq j reassembles to
# 1 & i = j \\ 0 & i \neq j. An intact \\ or a non-numeric join is a
# different shape and stays hands-off.
CASES_ENV_RE = re.compile(r"\\begin\{cases\}(?P<body>(?:(?!\\end\{cases\})[\s\S])*?)\\end\{cases\}")


# Interval opener left outside the block (note 1792129098534): an editing
# accident split \(\gamma \in [1, \infty)\) into bare "\gamma \in [" +
# "\(1, \infty)\)". The bare part is standalone-symbol commands ending in [,
# adjacent to a block whose content is interval notation (ASCII math chars,
# no CJK) — merge into one block. Applied only outside existing math blocks.
HALF_BRACKETED_INTERVAL_RE = re.compile(
    r"(?P<bare>(?:\\[a-zA-Z]+\s*)+\[)(?P<block>\\\((?P<inner>(?:(?!\\\(|\\\)).)*?)\\\))"
)
_INTERVAL_INNER_RE = re.compile(r"[\s0-9a-zA-Z\\{},+\-*/()\[\]]*")


def _fix_half_bracketed_interval(html_str):
    r"""Merge bare "commands [" + \(interval\) into a single inline block.

    The shape straddles an existing block, so whole-string matching with a
    position guard: a match starting inside an existing block is a legit
    already-wrapped interval — skip it (this also makes the fix idempotent).
    """
    block_spans = [m.span() for m in EXISTING_MATHJAX_BLOCK_RE.finditer(html_str)]

    def repl(m):
        if any(start <= m.start() < end for start, end in block_spans):
            return m.group(0)
        commands = re.findall(r"\\[a-zA-Z]+", m.group("bare"))
        if not all(STANDALONE_MATH_SYMBOL_RE.fullmatch(c) for c in commands):
            return m.group(0)
        inner = m.group("inner")
        if not _INTERVAL_INNER_RE.fullmatch(inner) or CJK_RE.search(inner):
            return m.group(0)
        return "\\(" + m.group("bare") + inner + "\\)"

    return HALF_BRACKETED_INTERVAL_RE.sub(repl, html_str)


def _fix_cases_row_separator(html_str):
    """Reinsert a \\ row separator lost between two cases rows."""

    def repl(m):
        body = m.group("body")
        if "\\\\" in body:
            return m.group(0)
        seps = list(re.finditer(r"&amp;|&", body))
        if len(seps) != 2:
            return m.group(0)
        middle = body[seps[0].end() : seps[1].start()]
        stripped = middle.rstrip()
        num_m = re.search(r"(\d+)$", stripped)
        if not num_m:
            return m.group(0)
        cut = stripped[: len(stripped) - len(num_m.group(1))].rstrip()
        fixed_middle = cut + " \\\\ " + num_m.group(1) + middle[len(stripped) :]
        new_body = body[: seps[0].end()] + fixed_middle + body[seps[1].start() :]
        return "\\begin{cases}" + new_body + "\\end{cases}"

    return CASES_ENV_RE.sub(repl, html_str)


def _fix_shuffled_arrow_operands(html_str):
    r"""Reassemble A\(\toX 或 Y\)\to\)Z / A\(\toX 或 Y\to\)Z into
    A\(\to\)X 或 Y\(\to\)Z."""

    def _fix(m):
        return "\\(%s\\)%s\\(%s\\)" % (m.group("op"), m.group("middle"), m.group("op"))

    html_str = SHUFFLED_ARROW_OPERAND_RE.sub(_fix, html_str)
    return SHUFFLED_ARROW_OPERAND_NOCLOSE_RE.sub(_fix, html_str)


def _fix_mangled_mathjax(html_str):
    """Repair mangled HTML tags inside/around MathJax blocks.

    Covers rich-text editor auto-italicization where '^*' or '_*' was
    split into '<i>...</i>' or '<em>...</em>' across math delimiters,
    leaving dangling '^' inside and pushing trailing LaTeX runs outside.
    """

    def _fix_block(m):
        opener = m.group(1)
        content = m.group(2)
        closer = m.group(3)
        trailing_latex = m.group(4) if len(m.groups()) >= 4 else ""

        # Strip empty formatting tags inside math content
        content = re.sub(
            r"<(?:i|em|b|strong|span)[^>]*>\s*</(?:i|em|b|strong|span)>",
            "",
            content,
            flags=re.IGNORECASE,
        )

        # Fix superscript/subscript operators ending with mangled HTML tag or bare '^'/'_'
        if re.search(r"[\^_](?:<(?:i|em)>)*\s*$", content):
            content = re.sub(r"([\^_])(?:<(?:i|em)>)*\s*$", r"\1*", content)
            if trailing_latex:
                content += trailing_latex
                trailing_latex = ""

        return opener + content + closer + (trailing_latex or "")

    html_str = MANGLED_ANKI_WITH_LATEX_RE.sub(_fix_block, html_str)
    html_str = ANKI_MATH_BLOCK_RE.sub(_fix_block, html_str)
    html_str = MANGLED_DELIM_WITH_LATEX_RE.sub(_fix_block, html_str)
    html_str = DELIM_MATH_BLOCK_RE.sub(_fix_block, html_str)

    # Clean dangling <i> or </i> right after math closer if followed by prose
    html_str = re.sub(
        "(</anki-mathjax>|\\\\\\)|\\\\])\\s*</?(?:i|em)>(\\s*[\\u4e00-\\u9fff\\s\\w.,;!?])",
        r"\1\2",
        html_str,
        flags=re.IGNORECASE,
    )
    return html_str


def _unwrap_mathjax_from_ignored_containers(html_str):
    """Unwrap MathJax blocks trapped inside ``<pre>`` or ``<code>`` tags.

    Anki's editor renders ``\\(...\\)`` / ``\\[...\\]`` by converting them to
    ``<anki-mathjax>`` itself, so it does not care about either wrapper.
    The reviewer's MathJax tex2jax preprocessor, however, skips ``<pre>``
    and ``<code>`` by default, so the same field shows raw code during
    review. Remove wrappers whose only real content is a MathJax block,
    and drop any ``<pre>`` tags left empty by the unwrap. Ordinary code
    and empty ``<code>`` elements are preserved.
    """
    if not re.search(r"<(?:pre|code)\b", html_str, re.IGNORECASE):
        return html_str

    soup = BeautifulSoup(html_str, "html.parser")
    math_block_re = re.compile(r"\\\[.*\\\]|\\\(.*\\\)", re.DOTALL)

    changed = True
    while changed:
        changed = False
        for container in soup.find_all(["pre", "code"]):
            text = container.get_text(strip=True)
            if re.fullmatch(math_block_re, text):
                container.unwrap()
                changed = True
                break

    for pre in list(soup.find_all("pre")):
        if not pre.get_text(strip=True):
            pre.decompose()

    return str(soup)


# Foreign annotation tools splice placeholder tokens like "[span_3](start_span)"
# into a formula, stranding its delimiters. Conversion cannot reconstruct the
# intended math around them and would only mangle the shards further — any
# segment containing them passes through untouched.
SPAN_PLACEHOLDER_RE = re.compile(r"\[span_\d+\]\((?:start|end)_span\)")


def _convert_dollar_to_mathjax(html_str):
    """Convert $...$ patterns to \\(...\\) MathJax inline notation.

    Only matches pairs of $ on the same logical line. Skips content that
    is already MathJax-wrapped, purely numeric, or whitespace-only.

    Additionally, a logical line consisting entirely of bare LaTeX (commands
    like \\frac/\\text but no $ delimiters at all) is wrapped whole in
    \\[...\\] display math.

    Args:
        html_str: Raw HTML content of an Anki field.

    Returns:
        Modified HTML string with $...$ converted to \\(...\\).
    """
    if not html_str:
        return html_str

    # Split into segments (alternating: content, delimiter, content, ...)
    segments = LINE_SPLIT_RE.split(html_str)

    result_parts = []
    open_delim = None  # inside a \[...\] / \(...\) block spanning lines
    pre_depth = 0
    for segment in segments:
        # If this segment is a delimiter (tag/newline), pass through unchanged
        if LINE_SPLIT_RE.match(segment):
            low = segment.lower()
            if low.startswith("<pre"):
                pre_depth += 1
            elif low.startswith("</pre"):
                pre_depth = max(0, pre_depth - 1)
            # Auto-close unclosed MathJax blocks before structural HTML boundaries
            if open_delim is not None and not low.startswith(("<br", "\n")):
                closer = "\\)" if open_delim == "(" else "\\]"
                result_parts.append(closer)
                open_delim = None
            result_parts.append(segment)
            continue

        in_pre_code = pre_depth > 0

        # Segments annotated by an external tool (span placeholders) are
        # beyond what conversion may touch — hands off, byte-identical.
        if SPAN_PLACEHOLDER_RE.search(segment):
            result_parts.append(segment)
            continue

        # Interior of a multi-line \[...\] block opened on an earlier line
        # is already math — pass through until the closing delimiter.
        if open_delim is not None:
            result_parts.append(segment)
            open_delim = _track_math_state(open_delim, segment)
            continue

        # If this segment starts an unclosed multi-line MathJax block, track state and pass through.
        new_open = _track_math_state(open_delim, segment)
        if new_open is not None:
            result_parts.append(segment)
            open_delim = new_open
            continue

        # If the segment already contains MathJax and has no dollar signs,
        # pass through unchanged unless it is a closed CJK prose line with
        # remaining bare LaTeX to convert.
        if "$" not in segment and ALREADY_MATHJAX_RE.search(segment):
            outside = EXISTING_MATHJAX_BLOCK_RE.sub(" ", segment)
            can_process = (
                segment.count("<anki-mathjax") == segment.count("</anki-mathjax>")
                and segment.count(r"\[") == segment.count(r"\]")
                and segment.count(r"\(") == segment.count(r"\)")
                and not re.search(
                    r"[\^_]\s*(?:</?(?:i|em)>)*\s*</anki-mathjax>",
                    segment,
                    re.IGNORECASE,
                )
                and not re.search(r"[\^_]\s*(?:</?(?:i|em)>)*\s*\\(?:\]|\))", segment)
                and CJK_RE.search(segment)
                and (
                    bool(BARE_LATEX_COMMAND_RE.search(outside))
                    or bool(SUB_SUPER_GROUP_RE.search(outside))
                    or bool(MATH_VAR_SUB_SUPER_RE.search(outside))
                    or bool(STANDALONE_MATH_SYMBOL_RE.search(outside))
                )
            )
            if not can_process:
                result_parts.append(segment)
                continue

        # Find and replace $$...$$ and $...$ pairs in this segment
        has_cjk = bool(CJK_RE.search(segment))

        def replace_match(m, _has_cjk=has_cjk):
            block_inner = m.group(1)  # from $$...$$
            inline_inner = m.group(2)  # from $...$

            inner = block_inner if block_inner is not None else inline_inner
            # Editor italicized a '*' after ^/_ inside the pair
            # (c_1^*, c_2^* → c_1^<i>, c_2^</i>) — restore the stars.
            inner = ITALIC_STAR_RE.sub(r"\1*", inner)

            if block_inner is not None:
                # $$...$$ → \[...\] (block/display MathJax)
                if _is_whitespace_only(inner):
                    return m.group(0)
                # $$ as slang for money: "big $$. ... pool $$." pairs up
                # with prose between — leave it alone.
                if not _looks_like_math_content(inner):
                    return m.group(0)
                return "\\[" + inner + "\\]"

            # $...$ → \(...\) (inline MathJax)

            # Skip purely numeric content (e.g., $100$) — unless the line has
            # CJK prose: Chinese text marks money with 元/美元 or an unpaired
            # $ prefix, so a paired $n$ there is a math count ($1$ 个苹果).
            if _is_purely_numeric(inner) and not _has_cjk:
                return m.group(0)  # return unchanged

            # A real closing $ is never immediately followed by a letter or
            # digit: that $ is the prefix of the next cashtag ($JD $BABA,
            # $ORCL/$MSFT), a currency amount ("for every $1 of ..."), or
            # part of an identifier (5npiei$lrn$1@thor.atcon.com). A pair
            # whose content starts with a \command is real LaTeX though —
            # cashtags/currency never do ($\mu$VT系综).
            nxt = m.string[m.end()] if m.end() < len(m.string) else ""
            if nxt.isascii() and nxt.isalnum() and not inner.lstrip().startswith("\\"):
                return m.group(0)  # return unchanged

            # Skip whitespace-only content
            if _is_whitespace_only(inner):
                return m.group(0)  # return unchanged

            # Stock cashtags ($INTC ... $SOI) and other prose between two
            # $ signs regex-match as a pair but are not math.
            if not _looks_like_math_content(inner):
                return m.group(0)  # return unchanged

            # Convert to MathJax inline
            return "\\(" + inner + "\\)"

        if not ALREADY_MATHJAX_RE.search(segment):
            converted = DOLLAR_PAIR_RE.sub(replace_match, segment)
        else:
            parts = []
            for piece in EXISTING_MATHJAX_BLOCK_RE.split(segment):
                if piece and not EXISTING_MATHJAX_BLOCK_RE.fullmatch(piece):
                    parts.append(DOLLAR_PAIR_RE.sub(replace_match, piece))
                else:
                    parts.append(piece)
            converted = "".join(parts)

        # Bare LaTeX (no $ anywhere): a whole-line formula becomes display
        # math; otherwise wrap just the embedded fragments inline.
        if converted == segment and "$" not in segment and not in_pre_code:
            if _looks_like_bare_latex(segment):
                core = segment.strip()
                lead = segment[: len(segment) - len(segment.lstrip())]
                trail = segment[len(segment.rstrip()) :]
                converted = lead + "\\[" + core + "\\]" + trail
            else:
                converted = _wrap_embedded_latex(segment)

        result_parts.append(converted)

    if open_delim is not None:
        closer = "\\)" if open_delim == "(" else "\\]"
        result_parts.append(closer)

    converted_html = "".join(result_parts)
    converted_html = _clean_mathjax_nbsp(converted_html)
    converted_html = _strip_inline_span_placeholders(converted_html)
    converted_html = _strip_span_placeholders_in_blocks(converted_html)
    converted_html = _fix_mathjax_braces(converted_html)
    converted_html = _fix_mangled_mathjax(converted_html)
    converted_html = _fix_text_mode_underscores(converted_html)
    converted_html = _fix_shuffled_text_labels(converted_html)
    converted_html = _fix_split_matrix_env(converted_html)
    converted_html = _fix_cases_row_separator(converted_html)
    converted_html = _fix_half_bracketed_interval(converted_html)
    converted_html = _fix_shuffled_arrow_operands(converted_html)
    converted_html = _unwrap_mathjax_from_ignored_containers(converted_html)
    return _inject_macro_defs(converted_html)


def _apply_mathjax(editor):
    """Read current field, convert $...$ to MathJax, write back."""
    if editor.note is None or editor.currentField is None:
        return
    idx = editor.currentField
    if idx < 0 or idx >= len(editor.note.fields):
        return

    html_str = editor.note.fields[idx]
    new_html = _convert_dollar_to_mathjax(html_str)

    # Only update if something actually changed. Always say what happened —
    # a silent no-op is indistinguishable from "the button did nothing",
    # which makes wrong-field focus impossible to diagnose.
    if new_html == html_str:
        tooltip(
            f"auto_mathjax: nothing to convert in field {idx + 1} — "
            "click into the field that contains the math first."
        )
        return

    editor.note.fields[idx] = new_html
    if not editor.addMode:
        try:
            editor.note.flush()
        except Exception as e:
            print(f"Error flushing note in auto_mathjax: {e}")
    try:
        editor.loadNoteKeepingFocus()
    except Exception as e:
        print(f"Error loading note in auto_mathjax: {e}")

    tooltip(f"auto_mathjax: converted field {idx + 1}.")


def on_auto_mathjax(editor: Editor) -> None:
    """Button handler: sync field from webview, then convert $...$ to MathJax."""
    editor.call_after_note_saved(lambda: _apply_mathjax(editor))


def on_editor_did_init_buttons(buttons: list, editor: Editor) -> None:
    btn = editor.addButton(
        ICON_PATH,
        "autoMathJax",
        on_auto_mathjax,
        tip="Auto MathJax: convert $...$ to inline MathJax (current field)",
    )
    buttons.append(btn)


gui_hooks.editor_did_init_buttons.append(on_editor_did_init_buttons)
