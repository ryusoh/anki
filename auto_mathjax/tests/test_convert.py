import sys
from unittest.mock import MagicMock

# Mock out aqt entirely so we can import the module outside of Anki
sys.modules["aqt"] = MagicMock()
sys.modules["aqt.editor"] = MagicMock()
sys.modules["aqt.gui_hooks"] = MagicMock()

from auto_mathjax import _convert_dollar_to_mathjax


# --- Test 1: Basic single conversion ---
def test_basic_single_conversion():
    html = "hello $x^2$ world"
    expected = "hello \\(x^2\\) world"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Test 2: Multiple pairs on same line ---
def test_multiple_on_same_line():
    html = "$a+b$ and $c+d$"
    expected = "\\(a+b\\) and \\(c+d\\)"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Test 3: Two lines, each converted independently ---
def test_two_lines_independent():
    html = "line1 $x$<br>line2 $y$"
    expected = "line1 \\(x\\)<br>line2 \\(y\\)"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Test 4: Lone dollar sign with no closing pair ---
def test_lone_dollar_no_pair():
    html = "cost is $100 today"
    assert _convert_dollar_to_mathjax(html) == html  # unchanged


# --- Test 5: Skip purely numeric content ---
def test_skip_purely_numeric():
    html = "price $100$ tax"
    assert _convert_dollar_to_mathjax(html) == html  # unchanged


def test_zero_scalar_converts():
    """Note 1789177765424: $0$ in math/physics prose ($0$ 乘以任何相因子还是 $0$)
    is mathematical zero, not a currency amount, and must convert to \\(0\\)."""
    html = "<b>当 \\(\\langle L \\rangle = 0\\) 时</b>：$0$ 乘以任何相因子还是 $0$。"
    expected = "<b>当 \\(\\langle L \\rangle = 0\\) 时</b>：\\(0\\) 乘以任何相因子还是 \\(0\\)。"
    assert _convert_dollar_to_mathjax(html) == expected


def test_isolated_zero_converts():
    assert _convert_dollar_to_mathjax("$0$") == "\\(0\\)"
    assert _convert_dollar_to_mathjax("$+0$") == "\\(+0\\)"
    assert _convert_dollar_to_mathjax("$-0$") == "\\(-0\\)"


def test_cjk_paired_numbers_convert():
    r"""Note 1790733660356: $1$ / $2$ counts in CJK math prose ("$1$ 个苹果
    加上 $1$ 个苹果等于 $2$ 个") are math operands, not currency amounts —
    Chinese prose marks money with 元/美元 or an unpaired $ prefix, never a
    paired $n$."""
    html = "在有限的世界里，$1$ 个苹果加上 $1$ 个苹果等于 $2$ 个。"
    expected = "在有限的世界里，\\(1\\) 个苹果加上 \\(1\\) 个苹果等于 \\(2\\) 个。"
    assert _convert_dollar_to_mathjax(html) == expected


def test_cjk_unpaired_currency_still_untouched():
    """Unpaired $-prefix amounts in CJK prose stay untouched."""
    html = "这本书卖 $100，那本书卖 $200。"
    assert _convert_dollar_to_mathjax(html) == html


# --- Test 6: Empty content between dollars ---
def test_empty_dollar_pair():
    html = "he paid $$"
    # $$ has nothing between them so our regex [^$\n]+? won't match
    assert _convert_dollar_to_mathjax(html) == html  # unchanged


# --- Test 7: Already MathJax — skip entire segment ---
def test_already_mathjax_inline():
    html = "already \\(x^2\\) done"
    assert _convert_dollar_to_mathjax(html) == html  # unchanged


# --- Test 8: Already in anki-mathjax tag ---
def test_already_anki_mathjax_tag():
    html = "<anki-mathjax>x</anki-mathjax>"
    assert _convert_dollar_to_mathjax(html) == html  # unchanged


# --- Test 9: Mixed — first line converts, second doesn't ---
def test_mixed_lines():
    html = "$x$ on line1<br>$100 on line2"
    expected = "\\(x\\) on line1<br>$100 on line2"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Test 10: Dollar pairs inside HTML formatting tags ---
def test_inside_bold_tags():
    html = "<b>$x^2$</b>"
    expected = "<b>\\(x^2\\)</b>"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Test 11: Dollar pair at end of line before br ---
def test_end_of_line_match():
    html = "$a+b$<br>next line"
    expected = "\\(a+b\\)<br>next line"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Test 12: Whitespace-only content — skip ---
def test_whitespace_only_skip():
    html = "$ $"
    assert _convert_dollar_to_mathjax(html) == html  # unchanged

    html2 = "$  $"
    assert _convert_dollar_to_mathjax(html2) == html2  # unchanged


# --- Test 13: Spaces inside valid math expression ---
def test_spaces_inside_math():
    html = "$x + y = z$ and plain text"
    expected = "\\(x + y = z\\) and plain text"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Test 14: Inside div tags ---
def test_inside_div_tags():
    html = "<div>$E=mc^2$</div>"
    expected = "<div>\\(E=mc^2\\)</div>"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Test 15: LaTeX commands preserved ---
def test_latex_commands_preserved():
    html = "$\\frac{1}{2}$"
    expected = "\\(\\frac{1}{2}\\)"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Test 16: Two currency amounts on one line — NOT a math pair ---
def test_currency_no_pair():
    """ "$5 and $10" would regex-match as the pair "$5 and $", but both $
    are immediately followed by a digit — that's currency, leave it alone."""
    html = "$5 and $10"
    assert _convert_dollar_to_mathjax(html) == html


def test_currency_pair_in_prose_untouched():
    """The closing sentence of the 'Quick Assets' card: two dollar amounts
    in one sentence must not be paired into math."""
    html = (
        "<div>This means the company has $1.67 in liquid assets "
        "for every $1 of current liabilities.</div>"
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_digit_leading_math_still_converts():
    """A $ pair whose content starts with a digit is still math when the
    closing $ is NOT followed by a digit."""
    html = "$2x$ terms"
    expected = "\\(2x\\) terms"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Test 17: Dollar on separate lines, no pairs ---
def test_dollars_on_separate_lines():
    html = "Cost $5<br>Refund $10"
    assert _convert_dollar_to_mathjax(html) == html  # unchanged


# --- Test 18: Idempotent — running twice gives same result ---
def test_idempotent():
    html = "hello $x^2$ world"
    first_pass = _convert_dollar_to_mathjax(html)
    second_pass = _convert_dollar_to_mathjax(first_pass)
    assert first_pass == second_pass == "hello \\(x^2\\) world"


# --- Test 19: Empty string ---
def test_empty_string():
    assert _convert_dollar_to_mathjax("") == ""


# --- Test 20: No dollar signs at all ---
def test_no_dollar_signs():
    html = "just plain text with <b>HTML</b> tags"
    assert _convert_dollar_to_mathjax(html) == html


# --- Test 21: Numeric with comma (currency format) ---
def test_numeric_with_comma():
    html = "$1,000$"
    assert _convert_dollar_to_mathjax(html) == html  # unchanged — purely numeric


# --- Test 22: Decimal number ---
def test_decimal_number():
    html = "$5.99$"
    assert _convert_dollar_to_mathjax(html) == html  # unchanged — purely numeric


# --- Test 23: Mixed math and text on complex line ---
def test_complex_line():
    html = "Given $x > 0$ and $y < 0$, find $x + y$"
    expected = "Given \\(x > 0\\) and \\(y < 0\\), find \\(x + y\\)"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Integration Tests ---
# These verify the button handler properly syncs the field before reading


def test_on_auto_mathjax_calls_save_first():
    """The button handler MUST call call_after_note_saved() to sync
    the webview content to editor.note.fields before reading it.
    Without this, the field data is stale and conversions are lost."""
    from auto_mathjax import on_auto_mathjax

    editor = MagicMock()
    on_auto_mathjax(editor)

    # Verify call_after_note_saved was called (not direct field access)
    editor.call_after_note_saved.assert_called_once()


def test_apply_mathjax_converts_and_reloads():
    """After syncing, _apply_mathjax should convert field content and reload."""
    from auto_mathjax import _apply_mathjax

    editor = MagicMock()
    editor.note.fields = ["$x^2$"]
    editor.currentField = 0
    editor.addMode = False

    _apply_mathjax(editor)

    assert editor.note.fields[0] == "\\(x^2\\)"
    editor.loadNoteKeepingFocus.assert_called_once()


# --- Double-Dollar (Block Math) Tests ---


def test_double_dollar_block_math():
    """$$...$$ should convert to \\[...\\] (block MathJax)."""
    html = "$$E = mc^2$$"
    expected = "\\[E = mc^2\\]"
    assert _convert_dollar_to_mathjax(html) == expected


def test_double_dollar_no_leftover_signs():
    """After converting $$...$$, no $ signs should remain."""
    html = "<div><div>$$E = 2h\\nu$$</div></div>"
    result = _convert_dollar_to_mathjax(html)
    # Check no stray $ left
    assert "$" not in result
    assert "\\[E = 2h\\nu\\]" in result


def test_mixed_block_and_inline():
    """$$...$$ (block) and $...$ (inline) should both convert correctly."""
    html = "$$E = mc^2$$<br>and $x^2$ is inline"
    expected = "\\[E = mc^2\\]<br>and \\(x^2\\) is inline"
    assert _convert_dollar_to_mathjax(html) == expected


def test_double_dollar_pmatrix_environment_converts():
    r"""Note 1788925412777: $$...\begin{pmatrix}...\end{pmatrix}...$$ — the
    environment name (pmatrix) must not count as leftover prose."""
    html = "$$ A = \\begin{pmatrix} a &amp; b \\\\ c &amp; d \\end{pmatrix} $$"
    expected = "\\[A = \\begin{pmatrix} a &amp; b \\\\ c &amp; d \\end{pmatrix}\\]"
    assert _convert_dollar_to_mathjax(html) == expected


def test_inline_dollar_pmatrix_environment_converts():
    r"""Same environment inside inline $...$ also converts."""
    html = "$\\begin{bmatrix} 1 &amp; 0 \\\\ 0 &amp; 1 \\end{bmatrix}$"
    expected = "\\(\\begin{bmatrix} 1 &amp; 0 \\\\ 0 &amp; 1 \\end{bmatrix}\\)"
    assert _convert_dollar_to_mathjax(html) == expected


def test_pmatrix_environment_idempotent():
    r"""Re-running the converter on converted pmatrix output changes nothing."""
    html = "$$\\begin{pmatrix} a &amp; b \\end{pmatrix}$$"
    first = _convert_dollar_to_mathjax(html)
    second = _convert_dollar_to_mathjax(first)
    assert first == second == "\\[\\begin{pmatrix} a &amp; b \\end{pmatrix}\\]"


def test_double_dollar_cases_with_row_spacing_converts():
    r"""Note 1797485603969: \\[8pt] is a LaTeX line break with optional spacing,
    not an opening \[ MathJax delimiter — $$...$$ and following $x_0$ must convert."""
    html = (
        "$$\\phi_i(x) = \\begin{cases} x, &amp; a \\\\[8pt] 0, &amp; b \\end{cases}$$\n"
        "(注：在最左端 $x_0$ 和最右端 $x_N$ 处)<ul><li>next</li></ul>"
    )
    first = _convert_dollar_to_mathjax(html)
    assert first == (
        "\\[\\phi_i(x) = \\begin{cases} x, &amp; a \\\\[8pt] 0, &amp; b \\end{cases}\\]\n"
        "(注：在最左端 \\(x_0\\) 和最右端 \\(x_N\\) 处)<ul><li>next</li></ul>"
    )
    assert _convert_dollar_to_mathjax(first) == first


def test_multiline_display_block_with_row_spacing_closes_cleanly():
    r"""\\[8pt] inside a multi-line \[...\] block must not distort math state."""
    html = "\\[\\begin{cases}\na \\\\[8pt]\nb\n\\end{cases}\\]<br>then $x_0$ here"
    expected = "\\[\\begin{cases}\na \\\\[8pt]\nb\n\\end{cases}\\]<br>then \\(x_0\\) here"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Bare LaTeX (no $ delimiters) Tests ---


def test_bare_latex_line_wrapped_as_block():
    """A whole line of bare LaTeX (no $ at all) should be wrapped in \\[...\\]."""
    html = (
        "<div>\\text{Percentage of Total Assets} = "
        "\\frac{\\text{Line Item}}{\\text{Total Assets}} \\times 100</div>"
    )
    expected = (
        "<div>\\[\\text{Percentage of Total Assets} = "
        "\\frac{\\text{Line Item}}{\\text{Total Assets}} \\times 100\\]</div>"
    )
    assert _convert_dollar_to_mathjax(html) == expected


def test_bare_latex_real_card_field():
    """The exact field HTML from the 'Vertical Common-Sized BS How it Works' card."""
    html = (
        "<div><b>Formula:</b></div><div><br></div><div>\n"
        "<div>\\text{Percentage of Total Assets} = "
        "\\frac{\\text{Line Item}}{\\text{Total Assets}} \\times 100</div></div>"
        "<div><br></div><div><b>Example:</b></div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert (
        "\\[\\text{Percentage of Total Assets} = "
        "\\frac{\\text{Line Item}}{\\text{Total Assets}} \\times 100\\]"
    ) in result
    # Surrounding prose/structure untouched
    assert result.startswith("<div><b>Formula:</b></div>")
    assert result.endswith("<div><b>Example:</b></div>")


def test_bare_latex_short_variables_ok():
    """Short variable names around commands still count as a formula line."""
    html = "<div>PV = \\frac{FV}{(1+r)^n}</div>"
    expected = "<div>\\[PV = \\frac{FV}{(1+r)^n}\\]</div>"
    assert _convert_dollar_to_mathjax(html) == expected


def test_bare_lambdabar_line_wrapped_as_block():
    """A bare \\lambdabar line is LaTeX too: \\lambdabar must match as its own
    command — \\lambda's trailing word boundary cannot prefix-match it."""
    html = "<div>\\lambdabar</div>"
    result = _convert_dollar_to_mathjax(html)
    # The bare line should be wrapped in display math
    assert "\\[\\lambdabar\\]" in result
    # A macro preamble should also be injected
    assert "\\def\\lambdabar" in result


def test_bare_latex_fragment_in_prose_wrapped_inline():
    """Prose stays prose; only the embedded LaTeX fragment is wrapped inline."""
    html = "The result is \\frac{1}{2} of the total amount"
    expected = "The result is \\(\\frac{1}{2}\\) of the total amount"
    assert _convert_dollar_to_mathjax(html) == expected


def test_bare_latex_windows_path_not_wrapped():
    """Backslash paths are not LaTeX."""
    html = "C:\\Users\\name\\frames"
    assert _convert_dollar_to_mathjax(html) == html


def test_bare_latex_plain_prose_not_wrapped():
    html = "each item is expressed as a percentage of total assets"
    assert _convert_dollar_to_mathjax(html) == html


def test_bare_latex_already_mathjax_skipped():
    html = "\\[\\frac{a}{b}\\]"
    assert _convert_dollar_to_mathjax(html) == html


def test_bare_latex_idempotent():
    html = "<div>\\frac{a}{b} \\times 100</div>"
    first = _convert_dollar_to_mathjax(html)
    second = _convert_dollar_to_mathjax(first)
    assert first == second == "<div>\\[\\frac{a}{b} \\times 100\\]</div>"


def test_bare_latex_line_with_dollars_left_to_dollar_logic():
    """If a line has $ pairs, the dollar logic owns it — no whole-line wrap."""
    html = "formula $\\frac{a}{b}$ here"
    expected = "formula \\(\\frac{a}{b}\\) here"
    assert _convert_dollar_to_mathjax(html) == expected


def test_bare_latex_line_with_inline_tags_wraps_fragments():
    """Inline HTML tags never end up inside math — each fragment wraps alone."""
    html = "<b>\\frac{a}{b}</b> \\times 100"
    expected = "<b>\\(\\frac{a}{b}\\)</b> \\(\\times 100\\)"
    assert _convert_dollar_to_mathjax(html) == expected


def test_embedded_latex_quick_assets_card():
    """The exact formula line from the 'Quick Assets' card: bold prose label,
    &nbsp; entities, then a bare \\frac fragment with numbers around it."""
    html = "<div><b>Quick Ratio</b>&nbsp;=&nbsp; \\frac{100,000}{60,000} = 1.67&nbsp;</div>"
    expected = (
        "<div><b>Quick Ratio</b>&nbsp;=&nbsp; \\(\\frac{100,000}{60,000} = 1.67\\)&nbsp;</div>"
    )
    assert _convert_dollar_to_mathjax(html) == expected


def test_embedded_latex_nested_text_args():
    """\\frac with nested \\text{...} arguments stays one fragment."""
    html = "<div><b>Ratio</b>: \\frac{\\text{Quick Assets}}{\\text{Current Liabilities}}</div>"
    expected = (
        "<div><b>Ratio</b>: \\(\\frac{\\text{Quick Assets}}{\\text{Current Liabilities}}\\)</div>"
    )
    assert _convert_dollar_to_mathjax(html) == expected


def test_embedded_latex_sentence_period_not_swallowed():
    """Trailing sentence punctuation stays outside the math wrap."""
    html = "computed as \\frac{1}{2}."
    expected = "computed as \\(\\frac{1}{2}\\)."
    assert _convert_dollar_to_mathjax(html) == expected


def test_embedded_latex_numbers_only_line_untouched():
    """A plain arithmetic line with no LaTeX command must stay untouched."""
    html = "<div><b>Quick Assets</b>&nbsp;=&nbsp; 50,000 + 20,000 + 30,000 = 100,000&nbsp;</div>"
    assert _convert_dollar_to_mathjax(html) == html


def test_embedded_latex_idempotent():
    html = "<b>Quick Ratio</b> = \\frac{100,000}{60,000} = 1.67"
    first = _convert_dollar_to_mathjax(html)
    second = _convert_dollar_to_mathjax(first)
    assert first == second == "<b>Quick Ratio</b> = \\(\\frac{100,000}{60,000} = 1.67\\)"


def test_embedded_latex_skipped_when_dollars_present():
    """Lines containing $ are left to the dollar logic entirely."""
    html = "Cash: $50,000 plus \\frac{1}{2}"
    assert _convert_dollar_to_mathjax(html) == html


# --- Dangling superscript/subscript: invalid LaTeX must not be wrapped ---


def test_dangling_superscript_not_wrapped():
    """$x^$ has a ^ with no operand — MathJax renders it as a red-on-yellow
    error. The add-on must leave it alone."""
    assert _convert_dollar_to_mathjax("$x^$") == "$x^$"


def test_dangling_subscript_not_wrapped():
    """$x_$ has a _ with no operand — also invalid LaTeX."""
    assert _convert_dollar_to_mathjax("$x_$") == "$x_$"


def test_leading_subscript_not_wrapped():
    """$^x$ is not valid standalone math."""
    assert _convert_dollar_to_mathjax("$^x$") == "$^x$"


def test_valid_superscript_still_converts():
    """$x^2$ and $x^*$ are valid and should still convert."""
    assert _convert_dollar_to_mathjax("$x^2$") == "\\(x^2\\)"
    assert _convert_dollar_to_mathjax("$x^*$") == "\\(x^*\\)"


def test_standalone_superscript_marker_converts():
    """Note 1797733773550: standalone $^*$ (conjugate transpose marker) in prose converts."""
    html = (
        "<ul><li><b>Penrose 条件（Moore-Penrose Conditions）</b>："
        "唯一确定任意矩阵 \\(A\\) 的伪逆 \\(A^+\\) 的四条代数公理"
        "（$^*$ 表示共轭转置，实矩阵即为转置）：</li></ul>"
    )
    expected = (
        "<ul><li><b>Penrose 条件（Moore-Penrose Conditions）</b>："
        "唯一确定任意矩阵 \\(A\\) 的伪逆 \\(A^+\\) 的四条代数公理"
        "（\\(^*\\) 表示共轭转置，实矩阵即为转置）：</li></ul>"
    )
    assert _convert_dollar_to_mathjax(html) == expected
    assert _convert_dollar_to_mathjax("$^*$") == "\\(^*\\)"
    assert _convert_dollar_to_mathjax("$^†$") == "\\(^†\\)"
    assert _convert_dollar_to_mathjax("$^'$") == "\\(^'\\)"
    # Idempotent on rerun
    assert _convert_dollar_to_mathjax(expected) == expected


def test_command_operand_superscript_converts():
    r"""$A = A^\dagger$ — the ^ operand is a \command. Stripping the command
    before the dangling-^ check must not orphan the operator."""
    assert _convert_dollar_to_mathjax("$A = A^\\dagger$") == "\\(A = A^\\dagger\\)"
    assert _convert_dollar_to_mathjax("$v_k^\\top$") == "\\(v_k^\\top\\)"


def test_command_operand_superscript_in_cjk_prose_converts():
    r"""厄米矩阵 note 1783829478698: $A = A^\dagger$ inline in CJK prose."""
    html = "满足 $A = A^\\dagger$ 的方阵"
    assert _convert_dollar_to_mathjax(html) == "满足 \\(A = A^\\dagger\\) 的方阵"


def test_command_base_subscript_and_superscript_convert():
    r"""Note 1795395743643: $\aleph_0$ — a \command acting as the base of _/^
    must not leave an orphaned leading _/^ when command names are stripped."""
    assert _convert_dollar_to_mathjax(r"$\aleph_0$") == r"\(\aleph_0\)"
    assert _convert_dollar_to_mathjax(r"$\gimel_0$") == r"\(\gimel_0\)"
    assert _convert_dollar_to_mathjax(r"$\hbar^2$") == r"\(\hbar^2\)"
    assert _convert_dollar_to_mathjax(r"$\aleph_\beta$") == r"\(\aleph_\beta\)"
    assert _convert_dollar_to_mathjax(r"$\textbf{x}_0$") == r"\(\textbf{x}_0\)"
    assert _convert_dollar_to_mathjax(r"$\gimel^$") == r"$\gimel^$"
    assert (
        _convert_dollar_to_mathjax(r"基数都是 \aleph_0（阿列夫零）")
        == r"基数都是 \(\aleph_0\)（阿列夫零）"
    )
    assert (
        _convert_dollar_to_mathjax(r"基数都是 \aleph（阿列夫）") == r"基数都是 \(\aleph\)（阿列夫）"
    )


def test_cardinal_number_note_aleph_zero_converts():
    r"""Regression for note 1795395743643: $\aleph_0$ inline alongside existing
    \( ... \) blocks in CJK prose must convert to \(\aleph_0\)."""
    html = (
        "<ul><li><b>无穷的大小分级</b>：康托尔发现无穷也有大小之分。"
        "自然数 \\(\\mathbb{N}\\)、整数 \\(\\mathbb{Z}\\)、有理数 \\(\\mathbb{Q}\\) "
        "都能一一对应，基数都是最小的可数无穷 $\\aleph_0$（阿列夫零）；"
        "而实数集 \\(\\mathbb{R}\\) 比它们更“大”，基数为连续统基数 "
        "\\(\\mathfrak{c} = 2^{\\aleph_0}\\)。</li>"
        "<li><b>与序数的对比</b>：序数看“排法”，基数看“多少”。"
        "\\(\\omega\\) 和 \\(\\omega+1\\) 是不同的序数（队形不同，后者有最后一个元素），"
        "但它们元素一样多，基数都是 $\\aleph_0$。</li></ul>"
    )
    expected = (
        "<ul><li><b>无穷的大小分级</b>：康托尔发现无穷也有大小之分。"
        "自然数 \\(\\mathbb{N}\\)、整数 \\(\\mathbb{Z}\\)、有理数 \\(\\mathbb{Q}\\) "
        "都能一一对应，基数都是最小的可数无穷 \\(\\aleph_0\\)（阿列夫零）；"
        "而实数集 \\(\\mathbb{R}\\) 比它们更“大”，基数为连续统基数 "
        "\\(\\mathfrak{c} = 2^{\\aleph_0}\\)。</li>"
        "<li><b>与序数的对比</b>：序数看“排法”，基数看“多少”。"
        "\\(\\omega\\) 和 \\(\\omega+1\\) 是不同的序数（队形不同，后者有最后一个元素），"
        "但它们元素一样多，基数都是 \\(\\aleph_0\\)。</li></ul>"
    )
    assert _convert_dollar_to_mathjax(html) == expected
    assert _convert_dollar_to_mathjax(expected) == expected


def test_three_letter_product_equation_converts():
    r"""Note 1795395517880: $PV = nRT$ — juxtaposed 3-letter variable products
    (nRT, mgh, NkT, etc.) in an expression with a math operator/relation must
    convert, while operator-less 3-letter cashtag/prose spans stay untouched."""
    html = (
        "<ul><li><b>定义</b>：出现在理想气体状态方程 $PV = nRT$ 中的比例常数，"
        "数值约为 \\(8.314\\ \\text{J/(mol}\\cdot\\text{K)}\\)。</li></ul>"
    )
    expected = (
        "<ul><li><b>定义</b>：出现在理想气体状态方程 \\(PV = nRT\\) 中的比例常数，"
        "数值约为 \\(8.314\\ \\text{J/(mol}\\cdot\\text{K)}\\)。</li></ul>"
    )
    assert _convert_dollar_to_mathjax(html) == expected
    assert _convert_dollar_to_mathjax(expected) == expected
    assert _convert_dollar_to_mathjax("$PE = mgh$") == "\\(PE = mgh\\)"
    assert _convert_dollar_to_mathjax("$nRT^{2}$") == "\\(nRT^{2}\\)"
    assert _convert_dollar_to_mathjax("$two-way$") == "$two-way$"
    assert _convert_dollar_to_mathjax("$and/or$") == "$and/or$"


def test_cjk_subscript_label_converts():
    r"""S参数 note 1791856470298: $S_{输出, 输入}$ — a subscript with an
    operand is math notation even without a relation or arithmetic
    operator; the CJK is a descriptive label."""
    html = "S参数的命名规则是：$S_{输出, 输入}$。"
    assert _convert_dollar_to_mathjax(html) == "S参数的命名规则是：\\(S_{输出, 输入}\\)。"


def test_cjk_braceless_subscript_converts():
    r"""$V_输入$ — same labeling convention without braces."""
    assert _convert_dollar_to_mathjax("$V_输入$") == "\\(V_输入\\)"


def test_pure_cjk_label_not_math():
    """$输入功率$ — a plain CJK phrase with no math structure stays
    untouched."""
    html = "$输入功率$ 的定义"
    assert _convert_dollar_to_mathjax(html) == html


def test_cjk_numeric_units_convert():
    r"""Numbers with CJK units are quantities, not prose or currency."""
    html = "用 $10牛$ 的力拉了 $1厘米$，重物上升了 $0.5厘米$，重 $20牛$。"
    expected = r"用 \(10牛\) 的力拉了 \(1厘米\)，重物上升了 \(0.5厘米\)，重 \(20牛\)。"
    result = _convert_dollar_to_mathjax(html)
    assert result == expected
    assert _convert_dollar_to_mathjax(result) == result


# --- Prose protection (shapes found by tools/sweep_transform.py) ---
# Cashtags, money slang, and finance commentary regex-match as $ pairs but
# must never convert. Each test pins the shape of a real mangled note.


def test_cashtag_list_not_math():
    """Note 1448934758847: a run of stock cashtags pairs up as $META $AMZN..."""
    html = (
        "So yes, please keep telling me about how $META $AMZN $GOOG and $MSFT "
        'are "cheap" on PE ratios where the E is a total mirage. <br>'
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_cashtag_pair_short_tickers_not_math():
    """Note 1764066539029: $GOOG ... $NVDA — short tickers with prose between."""
    html = "<div>$GOOG TPU vs $NVDA GPU</div>"
    assert _convert_dollar_to_mathjax(html) == html


def test_cashtag_adjacent_tickers_not_math():
    """Note about oil ETFs: $USO $OXY $XOM — content of the pair is one
    3-letter ticker plus trailing space."""
    html = "$USO $OXY $XOM  The eco-friendly International Energy Agency"
    assert _convert_dollar_to_mathjax(html) == html


def test_cashtag_japanese_prose_not_math():
    """Note 1428668343805: $INTC ... $SOI with Japanese prose between."""
    html = (
        "<div>1月に$INTCに35ドルの価格目標を出したとき、Bernsteinをピエロだと非難したよ。 "
        "一方、他の機関はこっそりロングポジションを取る（$SOIで見られるように）。</div>"
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_cashtag_single_letter_cjk_not_math():
    """Note 1780799245450: $MAと$V — two-letter/one-letter tickers, only CJK
    between the $ signs."""
    html = "<div>$MAと$Vはさらに極端です。彼らはほとんど在庫を持たず。</div>"
    assert _convert_dollar_to_mathjax(html) == html


def test_cashtag_anchor_then_currency_not_math():
    """Note 1440881107480: linked $baba cashtag pairs with the $ of US$100.80."""
    html = (
        '<a href="https://stocktwits.com/symbol/BABA">$baba</a> '
        "indicating an open at around US$100.80"
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_cashtag_linked_pair_not_math():
    """Note 1448934757006: two linked cashtags — the pair content spans
    HTML tags, which a formula never does."""
    html = (
        "YouTube is a hybrid of "
        '<a href="https://x.com/search?q=%24NFLX&amp;src=cashtag_click">$NFLX</a>, '
        '<a href="https://x.com/search?q=%24SPOT&amp;src=cashtag_click">$SPOT</a> '
        "&amp; TikTok -- with better margins."
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_double_dollar_money_slang_not_math():
    """Note 1436157395396: $$ as slang for money — the block-math branch
    must not pair 'big $$. ... pool $$.' into \\[...\\]."""
    html = (
        "You can’t run a campaign for POTUS without big $$. Most candidates "
        "don’t have it, so they lean on donors who pool $$. That group "
        "defines the campaign, tells people what to say."
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_double_dollar_money_slang_question_not_math():
    """Note 1631256811209 shape: 'making $$ off this? ... his $$?'"""
    html = (
        "Is always legitimate to ask ‘is this guy making $$ off this? "
        "Who is paying? Is what he says dictated by how he makes his $$?’"
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_trailing_currency_prose_not_math():
    """Note 1500235933005: amounts written as 60$ / 40$ pair across prose."""
    html = (
        "A lot of American companies become unprofitable with wti around 60$. "
        "They have to use the lowest cost wells. One of the reasons Warren "
        "buffet is buying OXY is they can break even around 40$ a barrel."
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_lone_dollar_prose_pair_not_math():
    """Note 1421507902490: 'tax drag $ and ... tax drag $ and ...' — bare $
    used as the word 'dollars', twice on one logical line."""
    html = (
        "<li>As investment horizon increases: tax drag $ and tax drag % "
        "increases</li><li>As investment return increases: tax drag $ and "
        "tax drag % increases</li>"
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_cashtag_slash_pair_not_math():
    """Note 1606615521635: $ORCL/$MSFT — the closing $ of the pair is really
    the next ticker's prefix (immediately followed by a letter)."""
    html = (
        "<div>I don't care for $ORCL/$MSFT as longs, but as a barometer for "
        "OAI, I don't think these stocks can languish forever</div>"
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_cashtag_two_letter_ticker_not_math():
    """Note 1740033936309: $BIDU $TENCENT $JD $BABA $PDD — the two-letter
    ticker $JD would pass the short-word check, but its closing $ starts
    the next cashtag."""
    html = (
        "<dd>$BIDU $TENCENT $JD $BABA $PDD  Look at the way these gems are "
        "bought up with any attempt to sell them down.</dd>"
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_usenet_message_id_not_math():
    """Note 1775888044474: message-ID 5npiei$lrn$1@thor.atcon.com — a $ pair
    inside an identifier, with a digit right after the closing $."""
    html = "message-ID <span>&lt;</span>5npiei$lrn$1@thor.atcon.com<span>&gt;</span>:"
    assert _convert_dollar_to_mathjax(html) == html


def test_mathml_annotation_displaystyle_untouched():
    """Note 1780300730631: MathML <annotation>{\\displaystyle ...} sources
    (Wikipedia paste) must not get fragments wrapped."""
    html = (
        "<annotation>{\\displaystyle \\left\\langle A\\bullet B\\right\\rangle "
        "={\\overline {\\left\\langle B\\bullet A\\right\\rangle }}}</annotation>"
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_mathml_annotation_displaystyle_with_digits_untouched():
    """Same note: {\\displaystyle ... \\Re _{\\geq 0}} — digits inside the
    run must not defeat the displaystyle guard."""
    html = (
        "<annotation>{\\displaystyle \\left\\langle A\\bullet A\\right\\rangle "
        "\\in \\Re _{\\geq 0}}</annotation>"
    )
    assert _convert_dollar_to_mathjax(html) == html


# --- Real math must still convert despite the prose guards ---


def test_inline_greek_in_cjk_prose_still_converts():
    """Note with 角速度（$\\omega$）: CJK around the pair is fine — only CJK
    inside the pair marks prose."""
    html = "<div>角速度（$\\omega$）表示<b>物体绕轴旋转的快慢</b>。</div>"
    expected = "<div>角速度（\\(\\omega\\)）表示<b>物体绕轴旋转的快慢</b>。</div>"
    assert _convert_dollar_to_mathjax(html) == expected


def test_inline_single_letter_with_prose_after_still_converts():
    """Note with $g$ (General Intelligence): a one-letter variable converts
    even though prose follows the pair."""
    html = "To hold <b>$g$ (General Intelligence)</b> constant"
    expected = "To hold <b>\\(g\\) (General Intelligence)</b> constant"
    assert _convert_dollar_to_mathjax(html) == expected


def test_single_word_pair_still_converts():
    """$math$ — a single word with no whitespace reads as a variable name,
    not prose (also pinned by test_missing.py fixtures)."""
    assert _convert_dollar_to_mathjax("$math$") == "\\(math\\)"


def test_multiletter_sub_superscripts_still_convert():
    """$f^{abc}$, $x_{max}$, $R_{abcd}$ — multi-letter index groupings in
    subscripts and superscripts must convert despite prose length checks."""
    assert _convert_dollar_to_mathjax("$f^{abc}$") == "\\(f^{abc}\\)"
    assert _convert_dollar_to_mathjax("$x_{max}$") == "\\(x_{max}\\)"
    assert _convert_dollar_to_mathjax("$R_{abcd}$") == "\\(R_{abcd}\\)"


def test_dollar_pair_command_followed_by_letter_converts():
    r"""Note 1790570937157: <b>$\mu$VT系综</b> — a $ pair whose content is a
    LaTeX command converts even when the closing $ is immediately followed
    by a letter. The alnum guard targets cashtags ($JD $BABA), which never
    start with a backslash."""
    html = "因此也被称为 <b>$\\mu$VT系综</b>。"
    expected = "因此也被称为 <b>\\(\\mu\\)VT系综</b>。"
    assert _convert_dollar_to_mathjax(html) == expected


def test_dollar_pair_command_followed_by_letter_with_existing_mathjax():
    r"""The exact line from note 1790570937157: existing \(\mu\) blocks on the
    line must not shield the remaining $\mu$VT pair from conversion."""
    html = (
        "* <b>固定的宏观量</b>：化学势（<b>\\(\\mu\\)</b>）、体积（<b>V</b>）、"
        "温度（<b>T</b>）。因此也被称为 <b>$\\mu$VT系综</b>。"
    )
    expected = (
        "* <b>固定的宏观量</b>：化学势（<b>\\(\\mu\\)</b>）、体积（<b>V</b>）、"
        "温度（<b>T</b>）。因此也被称为 <b>\\(\\mu\\)VT系综</b>。"
    )
    assert _convert_dollar_to_mathjax(html) == expected
    # Idempotent on rerun
    assert _convert_dollar_to_mathjax(expected) == expected


def test_dollar_conversion_on_line_with_existing_mathjax():
    """Note 1788832739484: A line already containing \\(...\\) MathJax blocks
    must still convert remaining $...$ pairs outside those blocks."""
    html = "<i>(其中 \\(A\\) 是规范场（比如胶子），\\(g\\) 是耦合常数,$f^{abc}$ 是李代数的结构常数)</i>"
    expected = "<i>(其中 \\(A\\) 是规范场（比如胶子），\\(g\\) 是耦合常数,\\(f^{abc}\\) 是李代数的结构常数)</i>"
    assert _convert_dollar_to_mathjax(html) == expected


def test_degree_superscript_circ_converts():
    """Note 1789176547572: angles and degrees like $1^\\circ$, $120^\\circ$,
    $0.001^\\circ$ must convert to \\(...\\) despite prose and dangling guards."""
    html = (
        "你可以转 $1^\\circ$，也可以转 $0.001^\\circ$<br>"
        "你只能转 $120^\\circ$、$240^\\circ$ 或 $360^\\circ$"
    )
    expected = (
        "你可以转 \\(1^\\circ\\)，也可以转 \\(0.001^\\circ\\)<br>"
        "你只能转 \\(120^\\circ\\)、\\(240^\\circ\\) 或 \\(360^\\circ\\)"
    )
    assert _convert_dollar_to_mathjax(html) == expected


def test_degree_superscript_on_line_with_existing_mathjax():
    """Note 1789176547572: line with existing <anki-mathjax> blocks converts
    remaining $...$ degree angles."""
    html = (
        "<anki-mathjax>U(1)</anki-mathjax> 或 <anki-mathjax>SO(2)</anki-mathjax> "
        "代表的是一个圆柱或圆盘的<b>连续旋转</b>（你可以转 $1^\\circ$，也可以转 $0.001^\\circ$，圆盘看起来都不变）。"
    )
    expected = (
        "<anki-mathjax>U(1)</anki-mathjax> 或 <anki-mathjax>SO(2)</anki-mathjax> "
        "代表的是一个圆柱或圆盘的<b>连续旋转</b>（你可以转 \\(1^\\circ\\)，也可以转 \\(0.001^\\circ\\)，圆盘看起来都不变）。"
    )
    assert _convert_dollar_to_mathjax(html) == expected


def test_bare_circ_formula_wraps():
    """Bare line with \\circ (function composition) wraps in display math."""
    assert _convert_dollar_to_mathjax(r"f \circ g") == r"\[f \circ g\]"


# --- Wikipedia {\displaystyle ...} pastes (note 1639716063357) ---


def test_wikipedia_displaystyle_paste_untouched():
    """{\\displaystyle O(\\log N)} next to its rendered <img> fallback:
    wrapping just '(\\log' would mangle it — a bare command with no braced
    or numeric operand is not a self-contained formula."""
    html = (
        "<dd><i>Time complexity:</i>&nbsp;{\\displaystyle O(\\log N)}"
        '<img src="14eea297b4387decf341763c39dc038e05744272">.</dd>'
    )
    assert _convert_dollar_to_mathjax(html) == html


# --- Interior of an existing multi-line \[...\] block (notes 1764121857247,
# --- 1764836660467): lines between \[ and \] are already math ---


def test_multiline_display_block_interior_untouched():
    # The \[...\] content itself must not be mangled; <pre> wrappers that
    # would hide it from the reviewer's MathJax are removed.
    html = (
        "<div><pre><pre><div>\\[\\begin{bmatrix}\n"
        "\\lambda &amp; 1 &amp; 0 &amp; \\cdots \\\\\n"
        "0 &amp; \\cdots &amp; 0 &amp; \\lambda\n"
        "\\end{bmatrix}\\]</div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert "<pre>" not in result
    assert "\\[\\begin{bmatrix}" in result
    assert "\\end{bmatrix}\\]" in result


def test_multiline_display_block_continuation_untouched():
    html = (
        "<div>\\[\\frac{\\partial L}{\\partial x_0}\n"
        "= \\frac{\\partial L}{\\partial x_n}\n"
        "\\cdot \\frac{\\partial x_n}{\\partial x_{n-1}}\n"
        "\\frac{\\partial x_1}{\\partial x_0}\\]<br>"
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_conversion_resumes_after_display_block():
    """The in-math state must close at \\] so later lines still convert."""
    html = "\\[a\n+ b\\]<br>then $x^2$ here"
    expected = "\\[a\n+ b\\]<br>then \\(x^2\\) here"
    assert _convert_dollar_to_mathjax(html) == expected


# --- CJK prose lines with stray LaTeX fragments (notes 1753244189584 &
# --- the Bernoulli-head note): never display-wrap a prose sentence ---


def test_cjk_prose_line_not_display_wrapped():
    html = "<ul><li><div>只玩几何优势为正的游戏：确保 (E\\ln(1+r)&gt;0)。</div>"
    expected = "<ul><li><div>只玩几何优势为正的游戏：确保 \\((E\\ln(1+r)&gt;0)\\)。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "\\[" not in result
    assert result == expected


def test_cjk_prose_greek_product_wrapped():
    r"""Note 1792127823734/1792127846378: a Greek letter times a single-letter
    variable (\sigma r — string tension times distance) is one product and
    wraps whole in \(…\)."""
    html = "<div>能量与长度成正比 \\sigma r，其中比例系数</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "\\(\\sigma r\\)，其中比例系数" in result


def test_cjk_prose_greek_product_idempotent():
    r"""The wrapped product must not be re-wrapped on a second pass."""
    html = "<div>能量与长度成正比 \\sigma r，其中比例系数</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_greek_product_not_inside_existing_block():
    r"""A product already inside \(...\) stays untouched."""
    html = "<div>长距势能 \\(V(r) = \\sigma r\\) 趋于线性</div>"
    assert _convert_dollar_to_mathjax(html) == html


def test_cjk_prose_greek_product_word_tail_kept():
    r"""A Greek command followed by an English word (\sigma random) is prose,
    not a product — the letter tail must not match."""
    html = "<div>这里 \\sigma random 不是乘积</div>"
    assert _convert_dollar_to_mathjax(html) == html


def test_cjk_prose_leftrightarrow_wrapped():
    r"""Note 1792128077289: \leftrightarrow stands alone between CJK words
    (铁磁相 \leftrightarrow 顺磁相) — the missing whitelist entry left it raw."""
    html = "<div>铁磁体发生二级连续相变（铁磁相 \\leftrightarrow 顺磁相）、宏观</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "铁磁相 \\(\\leftrightarrow\\) 顺磁相" in result


def test_cjk_prose_leftrightarrow_idempotent():
    r"""The wrapped arrow must not be re-wrapped on a second pass."""
    html = "<div>铁磁体发生二级连续相变（铁磁相 \\leftrightarrow 顺磁相）、宏观</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_span_placeholder_inside_intact_block_stripped():
    r"""Note 1792128077289: junk spliced INSIDE a coherent \(…\) block —
    \frac{1}{T -[span_1](end_span) T_C} — dejunked to \frac{1}{T - T_C}. The
    block's delimiters are balanced, so the pieces around the token are a
    complete formula, unlike the scattered TKNN shape."""
    html = (
        "<div>磁化率服从 \\(\\chi \\propto \\frac{1}{T -[span_1](end_span) T_C}\\) 的顺磁态</div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert "\\frac{1}{T - T_C}" in result
    assert "[span_1]" not in result


def test_span_placeholder_inside_block_idempotent():
    r"""The dejunked block must be stable on a second pass."""
    html = (
        "<div>磁化率服从 \\(\\chi \\propto \\frac{1}{T -[span_1](end_span) T_C}\\) 的顺磁态</div>"
    )
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_rho_g_product_wrapped():
    r"""Successor of the pinned-raw test: \rho g now wraps whole too — the
    old no-op expectation was a compromise that left literal \rho g text
    on the card; whole-product wrapping supersedes it."""
    html = (
        "<div>把压力 P、速度 v 和海拔 z 全部除以 \\rho g，都能化成“液柱高度”"
        "这个统一单位——这就是伯努利方程里的压头、速度头、位置头概念。</div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert "除以 \\(\\rho g\\)，都能化成" in result
    assert _convert_dollar_to_mathjax(result) == result


def test_cjk_definition_term_wrapped():
    """Bare LaTeX definition terms preceding colons on CJK lines are wrapped inline."""
    html = "<li><div>q(\\vartheta)：识别密度（Recognition Density），由智能体内部物理状态所参数化的变分概率分布。</div></li>"
    expected = "<li><div>\\(q(\\vartheta)\\)：识别密度（Recognition Density），由智能体内部物理状态所参数化的变分概率分布。</div></li>"
    assert _convert_dollar_to_mathjax(html) == expected


def test_cjk_definition_term_greek_and_multiple_args():
    r"""\vartheta: and p(s, \vartheta): definition terms wrap without touching prose."""
    html_theta = "<li><div>\\vartheta：环境隐藏状态（Hidden causes），外部世界中引发感官输入的不可见物理变量。</div></li>"
    expected_theta = "<li><div>\\(\\vartheta\\)：环境隐藏状态（Hidden causes），外部世界中引发感官输入的不可见物理变量。</div></li>"
    assert _convert_dollar_to_mathjax(html_theta) == expected_theta

    html_p = "<li><div>p(s, \\vartheta)：生成模型（Generative Model），智能体系统内部联合分布。</div></li>"
    expected_p = "<li><div>\\(p(s, \\vartheta)\\)：生成模型（Generative Model），智能体系统内部联合分布。</div></li>"
    assert _convert_dollar_to_mathjax(html_p) == expected_p


def test_cjk_definition_term_in_bold_tag():
    r"""Bold tags wrapping the term or term+colon are correctly handled."""
    html1 = "<li><div><b>q(\\vartheta)</b>：识别密度</div></li>"
    expected1 = "<li><div><b>\\(q(\\vartheta)\\)</b>：识别密度</div></li>"
    assert _convert_dollar_to_mathjax(html1) == expected1

    html2 = "<li><div><strong>\\vartheta：</strong>环境隐藏状态</div></li>"
    expected2 = "<li><div><strong>\\(\\vartheta\\)：</strong>环境隐藏状态</div></li>"
    assert _convert_dollar_to_mathjax(html2) == expected2

    html3 = "<li><div><strong>D_{\\mathrm{KL}} \\ge 0</strong>：相对熵</div></li>"
    expected3 = "<li><div><strong>\\(D_{\\mathrm{KL}} \\ge 0\\)</strong>：相对熵</div></li>"
    assert _convert_dollar_to_mathjax(html3) == expected3


def test_cjk_definition_term_idempotent():
    r"""Re-running conversion on wrapped definition terms is a no-op."""
    html = "<li><div>\\(q(\\vartheta)\\)：识别密度</div></li>"
    assert _convert_dollar_to_mathjax(html) == html


def test_cjk_definition_term_non_latex_prose_untouched():
    r"""Non-LaTeX terms preceding colons (single letters, English labels, CJK) remain untouched."""
    assert _convert_dollar_to_mathjax("<li>s：感官输入</li>") == "<li>s：感官输入</li>"
    assert _convert_dollar_to_mathjax("<li>A：事件A发生</li>") == "<li>A：事件A发生</li>"
    assert (
        _convert_dollar_to_mathjax("<div>Note: 这是一个注意说明</div>")
        == "<div>Note: 这是一个注意说明</div>"
    )
    assert _convert_dollar_to_mathjax("<div><strong>核心推论</strong>：自由能上界</div>") == (
        "<div><strong>核心推论</strong>：自由能上界</div>"
    )


def test_cjk_prose_embedded_math_runs_wrapped():
    r"""Bare LaTeX expressions embedded in CJK prose lines (even when other MathJax exists) are wrapped."""
    html = (
        "<div><strong>核心推论</strong>：由于 KL 散度非负，<strong>F \\ge -\\ln p(s)</strong>，"
        "自由能始终是惊奇度的<strong>数学上界</strong>。智能体要想在稳态（Homeostasis）中存活，"
        "就必须将感官惊奇度控制在有限范围内，而最小化 F 是在无法直接计算真实后验 p(\\vartheta \\mid s) 时"
        "唯一的全局可操作路径：</div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert r"<strong>\(F \ge -\ln p(s)\)</strong>" in result
    assert r"真实后验 \(p(\vartheta \mid s)\) 时" in result


def test_cjk_prose_line_with_existing_mathjax_and_embedded_latex():
    r"""Note 1789181725724: A line with existing MathJax definition term still converts subsequent embedded LaTeX."""
    html = (
        "<li><div><strong><anki-mathjax>D_{\\mathrm{KL}} \\ge 0</anki-mathjax></strong>："
        "内部主观信念 q(\\vartheta) 与外部真实后验 p(\\vartheta \\mid s) 之间的相对熵（Kullback-Leibler 散度）。</div></li>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert "<anki-mathjax>D_{\\mathrm{KL}} \\ge 0</anki-mathjax>" in result
    assert (
        r"内部主观信念 \(q(\vartheta)\) 与外部真实后验 \(p(\vartheta \mid s)\) 之间的相对熵"
        in result
    )


def test_cjk_prose_arrows_and_relations_wrapped():
    r"""Relations like q(\vartheta) \to p(\vartheta \mid s) and D_{\mathrm{KL}} \to 0 wrap properly."""
    html = "<li><div><strong>知觉（Perception）</strong>：更新内部状态让 q(\\vartheta) \\to p(\\vartheta \\mid s)，使得 D_{\\mathrm{KL}} \\to 0。</div></li>"
    result = _convert_dollar_to_mathjax(html)
    assert (
        r"让 \(q(\vartheta) \to p(\vartheta \mid s)\)，使得 \(D_{\mathrm{KL}} \to 0\)。" in result
    )


def test_cjk_prose_dim_operands_wrapped():
    r"""Note 1792117129099: \dim(G) - \dim(H) in CJK prose wraps as math."""
    html = "<div>必然涌现出 \\dim(G) - \\dim(H) 个无质量标量激发。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "必然涌现出 \\(\\dim(G) - \\dim(H)\\) 个无质量标量激发。" in result


def test_cjk_prose_vert_rangle_ket_wrapped():
    r"""Note 1792117129099: \vert{}0\rangle (vacuum ket) in CJK prose wraps as math."""
    html = "<div>系统的最低能量基态（真空态 \\vert{}0\\rangle）不具备该对称性。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "基态（真空态 \\(\\vert{}0\\rangle\\)）不具备" in result


def test_cjk_prose_subset_relation_wrapped():
    r"""Note 1792117129099: H \subset G subgroup relation in CJK prose wraps as math."""
    html = "<div>而是退化为子群 H \\subset G 的不变态。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "退化为子群 \\(H \\subset G\\) 的不变态。" in result


def test_cjk_prose_dim_vert_subset_idempotent():
    r"""The dim/ket/subset wraps must not double-wrap on a second pass."""
    html = (
        "<div>基态（真空态 \\vert{}0\\rangle）退化为子群 H \\subset G，"
        "涌现出 \\dim(G) - \\dim(H) 个激发。</div>"
    )
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_math_token_before_english_label_wrapped():
    r"""Note 1792117316515: \mathbb{Z}_2 followed by an English label (Non-trivial) — only the math token wraps."""
    html = "<div>\\(\\mathbb{Z}_2\\) 非平凡（\\mathbb{Z}_2 Non-trivial）</div>"
    result = _convert_dollar_to_mathjax(html)
    assert result == "<div>\\(\\mathbb{Z}_2\\) 非平凡（\\(\\mathbb{Z}_2\\) Non-trivial）</div>"


def test_cjk_prose_math_token_after_english_label_wrapped():
    r"""An English label followed by a math token (Trivial \\mathbb{Z}_2) — only the math token wraps."""
    html = "<div>结果分为（Trivial \\mathbb{Z}_2）两类。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert result == "<div>结果分为（Trivial \\(\\mathbb{Z}_2\\)）两类。</div>"


def test_cjk_prose_math_token_with_label_idempotent():
    r"""The math-token-before-label wrap must not double-wrap on a second pass."""
    html = "<div>\\(\\mathbb{Z}_2\\) 非平凡（\\mathbb{Z}_2 Non-trivial）</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_standalone_lt_relation_wrapped():
    r"""Note 1792117470122: A standalone \lt next to existing \(...\) math (（分布峰值） \lt 平均速率) wraps."""
    html = "<div>最概然速率 \\(v_p = \\sqrt{2k_B T/m}\\)（分布峰值） \\lt 平均速率。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "（分布峰值） \\(\\lt\\) 平均速率。" in result


def test_cjk_prose_standalone_relations_family_wrapped():
    r"""Standalone comparison/relation symbols (\leq, \geq, \neq, \to, \subset) wrap like standalone Greek."""
    html = "<div>条件 \\leq 边界，结果 \\geq 实测，取值 \\neq 预期，演化 \\to 终点，子群 \\subset 群。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "条件 \\(\\leq\\) 边界" in result
    assert "结果 \\(\\geq\\) 实测" in result
    assert "取值 \\(\\neq\\) 预期" in result
    assert "演化 \\(\\to\\) 终点" in result
    assert "子群 \\(\\subset\\) 群" in result


def test_cjk_prose_standalone_relations_idempotent():
    r"""The standalone relation wraps must not double-wrap on a second pass."""
    html = "<div>最概然速率（分布峰值） \\lt 平均速率，取值 \\neq 0。</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_equation_shaped_greek_formula_wrapped():
    r"""Note 1792117972870: \theta = \pi in CJK prose (而在正后方 \theta = \pi 处) wraps as math."""
    html = "<div>在正前方 \\(\\theta = 0\\) 处 K(0) = 1，而在正后方 \\theta = \\pi 处。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "而在正后方 \\(\\theta = \\pi\\) 处" in result


def test_cjk_prose_function_of_greek_wrapped():
    r"""A function command applied directly to a Greek letter (K = \cos\theta) is structured math."""
    html = "<div>倾斜因子写为 K = \\cos\\theta 时成立。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "倾斜因子写为 \\(K = \\cos\\theta\\) 时成立" in result


def test_cjk_prose_equation_shaped_idempotent():
    r"""The equation-shaped wraps must not double-wrap on a second pass."""
    html = "<div>在正后方 \\theta = \\pi 处，因子 K = \\cos\\theta 成立。</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_much_greater_than_with_operands_wrapped():
    r"""Note 1792119250626: D \gg 100 in CJK prose (长文本特征 D \gg 100) wraps as math."""
    html = "<div>在高维输入空间（如图像、长文本特征 D \\gg 100）中。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "长文本特征 \\(D \\gg 100\\)）中" in result


def test_cjk_prose_ll_gg_idempotent():
    r"""The \ll/\gg operand wraps must not double-wrap on a second pass."""
    html = "<div>低维情形 D \\ll 10，高维情形 D \\gg 100。</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_comparison_with_operands_wrapped():
    r"""Note 1792119439969: V \lt 1 in CJK prose (（通常 V \lt 1）) wraps as math."""
    html = "<div>归一化频率大幅减小（通常 V \\lt 1），基模无法束缚。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "大幅减小（通常 \\(V \\lt 1\\)），" in result


def test_cjk_prose_relation_operands_family_wrapped():
    r"""Operand-taking forms of standalone relation symbols (\sim, \cong, \simeq, \perp) wrap too."""
    html = "<div>左边 x \\sim y，结构 A \\cong B，近似 u \\simeq v，正交 a \\perp b。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "左边 \\(x \\sim y\\)，" in result
    assert "结构 \\(A \\cong B\\)，" in result
    assert "近似 \\(u \\simeq v\\)，" in result
    assert "正交 \\(a \\perp b\\)。" in result


def test_cjk_prose_relation_operands_idempotent():
    r"""The comparison/relation operand wraps must not double-wrap on a second pass."""
    html = "<div>通常 V \\lt 1 且 x \\sim y。</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_greek_symbol_after_english_phrase_wrapped():
    r"""Note 1792128839733: \nu after an English phrase in CJK prose (Kane-Mele Invariant, \nu) wraps."""
    html = "<div>Kane-Mele 不变量（Kane-Mele Invariant, \\nu）</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "Kane-Mele Invariant, \\(\\nu\\)" in result


def test_cjk_prose_greek_after_english_idempotent():
    r"""The trailing-greek wrap must not double-wrap on a second pass."""
    html = "<div>Kane-Mele 不变量（Kane-Mele Invariant, \\nu）</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_escaped_percent_wrapped():
    r"""Note 1792119439969: 1\% in CJK prose (内部提取 1\% 光信号) wraps as math."""
    html = "<div>EDFA 内部提取 1\\% 光信号做自动功率控制。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "内部提取 \\(1\\%\\) 光信号" in result


def test_cjk_prose_escaped_percent_idempotent():
    r"""The escaped-percent wrap must not double-wrap on a second pass."""
    html = "<div>EDFA 内部提取 1\\% 光信号。</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_standalone_greek_symbols_wrapped():
    r"""Standalone Greek letters and symbols in CJK prose (\vartheta, \mu, \theta, \Pi) are wrapped."""
    html = "<div>在假定外部状态为 \\vartheta 的条件下。如果 \\mu 代表放电，突触权重 \\theta 和精度 \\Pi 执行梯度下降。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert r"外部状态为 \(\vartheta\) 的条件下" in result
    assert r"如果 \(\mu\) 代表放电" in result
    assert r"突触权重 \(\theta\) 和精度 \(\Pi\) 执行" in result


def test_cjk_prose_nbsp_preceding_formula_wrapped():
    r"""Note 1789182055386: &nbsp; preceding a bare LaTeX formula in CJK prose wraps properly."""
    html = (
        "<li><div><strong>预测误差（Prediction Error）：</strong>&nbsp;"
        "\\varepsilon^{(i)} = \\mu^{(i-1)} - g^{(i)}(\\mu^{(i)})，即底层实际放电率与高层预期放电率的差值。</div></li>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert r"&nbsp;\(\varepsilon^{(i)} = \mu^{(i-1)} - g^{(i)}(\mu^{(i)})\)" in result


def test_cjk_prose_braced_superscript_with_existing_mathjax():
    r"""Note 1789182075655: Variables with braced superscripts like G^{(i+1)T} wrap on lines with existing MathJax."""
    html = (
        "<div>这构成了双向信息流：<strong>自下而上的误差传递</strong>（\\(-\\xi^{(i)}\\)）驱动修正，"
        "<strong>自上而下的预测</strong>（G^{(i+1)T} 代表雅可比矩阵）提供约束。</div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert r"（\(-\xi^{(i)}\)）" in result
    assert r"（\(G^{(i+1)T}\) 代表雅可比矩阵）" in result


def test_cjk_prose_full_user_input_converts():
    r"""Full user input converts all bare LaTeX formulas and standalone symbols while leaving prose intact."""
    html = (
        "精度（Accuracy）：在假定外部状态为 \\vartheta 的条件下，感官数据被准确预测的平均似然。"
        "预测误差（Prediction Error）： \\varepsilon^{(i)} = \\mu^{(i-1)} - g^{(i)}(\\mu^{(i)})，即底层实际放电率与高层预期放电率的差值。"
        " ）驱动修正，自上而下的预测（G^{(i+1)T} 代表雅可比矩阵）提供约束。"
        "如果 \\mu 代表快时间尺度的神经放电，突触权重 \\theta 和精度 \\Pi 则在慢时间尺度上同样执行梯度下降。"
    )
    result = _convert_dollar_to_mathjax(html)
    assert r"在假定外部状态为 \(\vartheta\) 的条件下" in result
    assert (
        r"预测误差（Prediction Error）： \(\varepsilon^{(i)} = \mu^{(i-1)} - g^{(i)}(\mu^{(i)})\)，即底层"
        in result
    )
    assert r"自上而下的预测（\(G^{(i+1)T}\) 代表雅可比矩阵）" in result
    assert r"如果 \(\mu\) 代表快时间尺度的神经放电" in result
    assert r"突触权重 \(\theta\) 和精度 \(\Pi\) 则在慢时间尺度上同样执行梯度下降。" in result


def test_cjk_prose_hyphenated_greek_compound_wrapped():
    r"""Note 1789181962092: Greek letters in hyphenated compounds like \epsilon-greedy wrap math portion."""
    html = (
        "<div>算法通常依赖启发式机制（如 \\epsilon-greedy）或通过增加辅助的"
        "<b>内在动机（Intrinsic Reward）</b>模块来引导智能体探索。</div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert r"（如 \(\epsilon\)-greedy）" in result
    assert "<b>内在动机（Intrinsic Reward）</b>" in result


def test_cjk_prose_full_integral_formula_wrapped():
    r"""Note 1789182055386: Complete integral formulas with equation and differential wrap properly in CJK prose."""
    html = (
        "<div>将此代入自由能积分公式 F = \\int q \\ln(q/p) d\\vartheta，"
        "在均值 \\(\\mu\\) 处进行泰勒展开并忽略高阶项。</div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert r"自由能积分公式 \(F = \int q \ln(q/p) d\vartheta\)，在均值 \(\mu\) 处" in result


def test_cjk_prose_subscripted_variable_wrapped():
    r"""Note 1789181914368: Subscripted variable r_t in CJK prose (even with existing MathJax on line) wraps properly."""
    html = (
        "<li><p>\\(p(o_\\tau)\\)：<strong>先验观测偏好</strong>。"
        "在 ActInf 中，没有外部的 r_t，所谓的“目标”仅仅是智能体天生期望看到的观测分布。</p></li>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert r"没有外部的 \(r_t\)，所谓的“目标”" in result


def test_cjk_definition_term_subscripted_variable_wrapped():
    r"""Note 1789181914368: Subscripted variable definition term r_t: wraps properly."""
    html = "<li><p>r_t：环境给定的外部客观奖励。</p></li>"
    result = _convert_dollar_to_mathjax(html)
    assert "<li><p>\\(r_t\\)：环境给定的外部客观奖励。</p></li>" == result


def test_dollar_pair_cjk_math_formula_converts():
    r"""Note 1789186931269: $...$ equations containing CJK variable/term names convert to \(...\)."""
    html = (
        "<div>公式变成：$K = 预测误差 / (预测误差 + 0) = 1$。"
        "公式变成：$K = 预测误差 / 无限大 = 0$。</div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert r"公式变成：\(K = 预测误差 / (预测误差 + 0) = 1\)。" in result
    assert r"公式变成：\(K = 预测误差 / 无限大 = 0\)。" in result

    # Negative guards: CJK prose or currency pairs must not convert
    assert (
        _convert_dollar_to_mathjax("<div>花费 $100 和 $200</div>") == "<div>花费 $100 和 $200</div>"
    )
    assert (
        _convert_dollar_to_mathjax("<div>买一件 $100，买两件 $200</div>")
        == "<div>买一件 $100，买两件 $200</div>"
    )
    assert (
        _convert_dollar_to_mathjax("<div>这个 $苹果 and 香蕉 = 100$ 是测试</div>")
        == "<div>这个 $苹果 and 香蕉 = 100$ 是测试</div>"
    )


def test_real_world_input():
    """The user's exact real-world input — mixed block and inline math."""
    html = (
        "<ul><li><div>能量叠加公式：</div>"
        "<div><div>$$E = 2h\\nu = 2 \\times 0.8\\text{ eV} = 1.6\\text{ eV} &gt; 1.12\\text{ eV}$$</div></div>"
        "</li><li><div>1.6 eV 的总能量瞬间击穿了硅的能隙约束，电子成功跃迁。原本透明的硅波导，突然变成了"
        "<b>吸收光信号的黑洞</b>。最致命的是，TPA的发生概率与光强（Intensity, $I$）的"
        "<b>平方</b>成正比（$I^2$）。光功率稍微加一点，信号吸收率呈指数级飙升。</div></li></ul>"
    )
    result = _convert_dollar_to_mathjax(html)

    # Block math: $$ should be fully removed, converted to \[...\]
    assert "$$" not in result
    assert (
        "\\[E = 2h\\nu = 2 \\times 0.8\\text{ eV} = 1.6\\text{ eV} &gt; 1.12\\text{ eV}\\]"
        in result
    )
    # No stray $ around the block math
    assert "$\\[" not in result
    assert "\\]$" not in result

    # Inline math: $I$ and $I^2$ should convert to \(...\)
    assert "\\(I\\)" in result
    assert "\\(I^2\\)" in result
    # No stray $ for inline either
    assert "$I$" not in result
    assert "$I^2$" not in result


# --- Macro injection: \lambdabar → \def\lambdabar{...} preamble ---


def test_lambdabar_inline_gets_def_preamble():
    r"""$\lambdabar$ converts to \\(...\\) and a \\def preamble is injected."""
    html = r"$\lambdabar = \lambda_C / 2\pi$"
    result = _convert_dollar_to_mathjax(html)
    # The preamble block should appear exactly once
    assert r"\def\lambdabar" in result
    # The original math should still be wrapped
    assert r"\(\lambdabar = \lambda_C / 2\pi\)" in result


def test_lambdabar_already_wrapped_gets_def_preamble():
    r"""Already-wrapped \\(\lambdabar\\) still gets a \\def preamble."""
    html = r"\(\lambdabar\)"
    result = _convert_dollar_to_mathjax(html)
    assert r"\def\lambdabar" in result


def test_lambdabar_bare_block_gets_def_preamble():
    r"""A bare \lambdabar line wrapped as display math gets a \def preamble."""
    html = r"<div>\lambdabar</div>"
    result = _convert_dollar_to_mathjax(html)
    assert r"\def\lambdabar" in result
    assert r"\[\lambdabar\]" in result


def test_lambdabar_def_injected_only_once():
    r"""Multiple occurrences of \lambdabar produce only one \def."""
    html = r"$\lambdabar$ and $\lambdabar$"
    result = _convert_dollar_to_mathjax(html)
    assert result.count(r"\def\lambdabar") == 1


def test_no_lambdabar_no_preamble():
    r"""Fields without \lambdabar get no preamble injection."""
    html = r"$\lambda$"
    result = _convert_dollar_to_mathjax(html)
    assert r"\def\lambdabar" not in result


def test_lambdabar_def_not_duplicated_on_rerun():
    r"""Running the converter on already-converted output doesn't add a second \def."""
    html = r"$\lambdabar$"
    first = _convert_dollar_to_mathjax(html)
    second = _convert_dollar_to_mathjax(first)
    assert second.count(r"\def\lambdabar") == 1


def test_grassmannian_gets_operatorname_macro():
    r"""Grassmannian \Gr gets one operatorname definition and stays idempotent."""
    html = r"记 \(\Gr(p, D)\)，且 \(\dim \Gr(p,D) = p(D-p)\)。"
    result = _convert_dollar_to_mathjax(html)
    assert result.startswith(r"\(\def\Gr{\operatorname{Gr}}\)")
    assert result.count(r"\def\Gr{") == 1
    assert r"\(\Gr(p, D)\)" in result
    assert _convert_dollar_to_mathjax(result) == result


# --- Macro injection: \oiint / \oiiint (esint closed integrals) ---
# Anki's bundled MathJax has no esint extension, so \oiint / \oiiint render
# as red "undefined control sequence" errors. They get \def preambles that
# emulate the glyphs (circle overlaid on \iint / \iiint) via CUSTOM_MACROS.


def test_oiint_anki_mathjax_gets_def_preamble():
    r"""A field using <anki-mathjax>\oiint</anki-mathjax> gets a \def\oiint preamble."""
    html = r"closed surface: <anki-mathjax>\oiint</anki-mathjax>"
    result = _convert_dollar_to_mathjax(html)
    assert r"\def\oiint{" in result
    # Emulated as a circle overlaid on \iint
    assert r"\iint" in result
    # The original math block is untouched
    assert r"<anki-mathjax>\oiint</anki-mathjax>" in result


def test_oiiint_anki_mathjax_gets_def_preamble():
    r"""A field using <anki-mathjax>\oiiint</anki-mathjax> gets a \def\oiiint preamble."""
    html = r"closed volume: <anki-mathjax>\oiiint</anki-mathjax>"
    result = _convert_dollar_to_mathjax(html)
    assert r"\def\oiiint{" in result
    assert r"\iiint" in result


def test_oiint_defs_not_duplicated_on_rerun():
    r"""Re-running the converter on converted output adds no second \def."""
    html = r"<anki-mathjax>\oiint</anki-mathjax> and <anki-mathjax>\oiiint</anki-mathjax>"
    first = _convert_dollar_to_mathjax(html)
    assert first.count(r"\def\oiint{") == 1
    assert first.count(r"\def\oiiint{") == 1
    second = _convert_dollar_to_mathjax(first)
    assert second.count(r"\def\oiint{") == 1
    assert second.count(r"\def\oiiint{") == 1


def test_no_closed_integral_no_preamble():
    r"""Fields without \oiint / \oiiint get no closed-integral preamble."""
    html = r"<anki-mathjax>\oint_C</anki-mathjax>"
    result = _convert_dollar_to_mathjax(html)
    assert r"\def\oiint{" not in result
    assert r"\def\oiiint{" not in result


def test_oiint_macro_centers_circle_over_integral():
    r"""Bare and subscripted \oiint overlay a centered circle without shifting \iint."""
    html = r"\(\oiint\) and \(\oiint_S\)"
    result = _convert_dollar_to_mathjax(html)
    assert r"\def\oiint{\mathop{\iint\mathrlap{\mkern-25mu\bigcirc}}}" in result


def test_oiiint_macro_centers_circle_over_integral():
    r"""\oiiint centers its circle over the wider \iiint glyph."""
    html = r"\(\oiiint\)"
    result = _convert_dollar_to_mathjax(html)
    assert r"\def\oiiint{\mathop{\iiint\mathrlap{\mkern-30mu\bigcirc}}}" in result


# --- Standalone integral symbols (\oint / \oiint / \oiiint) in prose ---
# Chinese physics notes mention the symbols inline ("你问的 \oint 是…"),
# not as formulas. These self-contained glyphs take no operand, so they are
# wrapped even in CJK prose lines (where embedded-run wrapping is normally
# skipped); \oint_C-style uses with operands are left alone.


def test_standalone_oint_wrapped_in_cjk_prose():
    r"""A bare \oint symbol inside a CJK prose line is wrapped inline."""
    html = r"<ul><li>你问的 <b>\oint</b> 是沿<b>闭合曲线</b>的线积分。&nbsp;</li></ul>"
    result = _convert_dollar_to_mathjax(html)
    assert r"<b>\(\oint\)</b>" in result
    # CJK prose and surrounding tags are untouched
    assert "你问的" in result
    assert "<b>闭合曲线</b>" in result


def test_standalone_oiint_and_oint_wrapped_in_cjk_prose():
    r"""Mixed \oint / \oiint symbols in one CJK line are each wrapped."""
    html = r"<li>如果说 \oint 常用于计算环路环量（如安培环路定理），那么 \oiint 就是计算闭合曲面通量（如高斯定理）。</li>"
    result = _convert_dollar_to_mathjax(html)
    assert r"\(\oint\)" in result
    assert r"\(\oiint\)" in result


def test_oint_with_subscript_not_wrapped_in_cjk_prose():
    r"""\oint_C takes an operand — not a standalone symbol, left alone."""
    html = r"<li>沿闭合路径的积分 \oint_C 表示环量。</li>"
    result = _convert_dollar_to_mathjax(html)
    assert r"\(\oint" not in result


def test_standalone_oiint_symbol_gets_macro_preamble():
    r"""A \oiint symbol wrapped from prose also triggers the \def preamble."""
    html = r"<li>高斯定理用的是 <b>\oiint</b>，即沿闭合曲面的面积分。</li>"
    result = _convert_dollar_to_mathjax(html)
    assert r"\(\oiint\)" in result
    assert r"\def\oiint{" in result


def test_standalone_symbols_not_double_wrapped_on_rerun():
    r"""Re-running the converter does not re-wrap an already-wrapped \oint."""
    html = r"<li>你问的 <b>\oint</b> 是沿闭合曲线的线积分。</li>"
    first = _convert_dollar_to_mathjax(html)
    second = _convert_dollar_to_mathjax(first)
    assert second == first


def test_standalone_oint_wrapped_in_english_prose():
    r"""A bare \oint symbol in an English prose line is also wrapped."""
    html = r"the symbol \oint denotes a closed loop integral"
    result = _convert_dollar_to_mathjax(html)
    assert r"\(\oint\)" in result


# --- &nbsp; cleaning inside <anki-mathjax> blocks ---


def test_amp_nbsp_stripped_from_anki_mathjax_block():
    r"""&amp;nbsp; padding inside a block <anki-mathjax> is removed."""
    html = (
        '<anki-mathjax block="true">'
        "&amp;nbsp;&amp;nbsp; U(P_0) = \\frac{1}{4\\pi}"
        "\n&amp;nbsp;&amp;nbsp; </anki-mathjax>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert "&amp;nbsp;" not in result
    assert "U(P_0) = \\frac{1}{4\\pi}" in result


def test_amp_nbsp_stripped_from_anki_mathjax_inline():
    r"""&amp;nbsp; inside an inline <anki-mathjax> is removed."""
    html = "<anki-mathjax>&amp;nbsp;x^2&amp;nbsp;</anki-mathjax>"
    result = _convert_dollar_to_mathjax(html)
    assert "&amp;nbsp;" not in result
    assert "x^2" in result


def test_plain_nbsp_entity_stripped_from_anki_mathjax():
    r"""Plain &nbsp; entity inside <anki-mathjax> is also removed."""
    html = "<anki-mathjax>&nbsp;\\alpha&nbsp;</anki-mathjax>"
    result = _convert_dollar_to_mathjax(html)
    assert "&nbsp;" not in result
    assert "\\alpha" in result


def test_unicode_nbsp_stripped_from_anki_mathjax():
    r"""Unicode NBSP (U+00A0) inside <anki-mathjax> is removed."""
    html = "<anki-mathjax>\u00a0\\beta\u00a0</anki-mathjax>"
    result = _convert_dollar_to_mathjax(html)
    assert "\u00a0" not in result
    assert "\\beta" in result


def test_nbsp_outside_anki_mathjax_preserved():
    r"""&nbsp; outside <anki-mathjax> is not touched."""
    html = "hello&nbsp;<anki-mathjax>x</anki-mathjax>&nbsp;world"
    result = _convert_dollar_to_mathjax(html)
    assert result.startswith("hello&nbsp;")
    assert result.endswith("&nbsp;world")


def test_amp_nbsp_stripped_from_display_math_block():
    r"""&amp;nbsp; inside \\[...\\] display math is cleaned."""
    html = "\\[&amp;nbsp;&amp;nbsp; U(P_0) = \\frac{1}{4\\pi}\\]"
    result = _convert_dollar_to_mathjax(html)
    assert "&amp;nbsp;" not in result
    assert "\\[U(P_0) = \\frac{1}{4\\pi}\\]" in result


def test_amp_nbsp_stripped_from_inline_math():
    r"""&amp;nbsp; inside \\(...\\) inline math is cleaned."""
    html = "\\(&amp;nbsp;x^2&amp;nbsp;\\)"
    result = _convert_dollar_to_mathjax(html)
    assert "&amp;nbsp;" not in result
    assert "\\(x^2\\)" in result


def test_real_kirchhoff_field_cleaned():
    r"""Real card: &amp;nbsp; padding inside \\[...\\] display math with newline."""
    html = (
        "&nbsp;&nbsp;&nbsp;&nbsp;"
        "\\[&amp;nbsp;&amp;nbsp;&amp;nbsp; U(P_0) = \\frac{1}{4\\pi}"
        "\n&amp;nbsp;&amp;nbsp;&amp;nbsp; \\]"
    )
    result = _convert_dollar_to_mathjax(html)
    assert "&amp;nbsp;" not in result
    assert "U(P_0) = \\frac{1}{4\\pi}" in result
    # nbsp OUTSIDE the math block is preserved
    assert result.startswith("&nbsp;")


# --- MathJax inside <pre>/<code> tags (reviewer skips them; editor does not) ---


def test_mathjax_inside_pre_is_unwrapped():
    r"""\[...\] inside <pre> is unwrapped so the reviewer MathJax sees it.

    The editor renders \\(...\\) / \\[...\\] as <anki-mathjax> regardless of
    surrounding <pre>, but MathJax tex2jax in the reviewer skips <pre> by
    default. The add-on must unwrap math so it renders during review.
    """
    html = "<pre>\\[x^2\\]</pre>"
    assert _convert_dollar_to_mathjax(html) == "\\[x^2\\]"


def test_inline_mathjax_inside_pre_is_unwrapped():
    r"""\\(...\\) inside <pre> is unwrapped too."""
    html = "<p><pre>\\(x^2\\)</pre></p>"
    assert _convert_dollar_to_mathjax(html) == "<p>\\(x^2\\)</p>"


def test_inline_mathjax_inside_code_is_unwrapped():
    r"""MathJax inside <code> is unwrapped; ordinary code stays untouched."""
    html = (
        "<ul><li><b>q/k/v 投影</b>：KDA 中 <code>\\(q = W_q · x\\)</code>、"
        "<code>\\(k = W_k · x\\)</code>、<code>\\(v = W_v · x\\)</code>；"
        "代码 <code>f_a_proj</code> 保持不变。</li></ul>"
    )
    expected = (
        "<ul><li><b>q/k/v 投影</b>：KDA 中 \\(q = W_q · x\\)、"
        "\\(k = W_k · x\\)、\\(v = W_v · x\\)；"
        "代码 <code>f_a_proj</code> 保持不变。</li></ul>"
    )
    assert _convert_dollar_to_mathjax(html) == expected


def test_real_card_mathjax_unwrapped_from_nested_pre():
    r"""Real card with front field '相似标准型' had MathJax inside nested <pre>."""
    html = (
        "<div><pre><pre><div>\\[\\begin{bmatrix}\n"
        "\\lambda &amp; 1 &amp; 0 &amp; \\cdots \\\\\n"
        "0 &amp; \\lambda &amp; 1 &amp; \\cdots \\\\\n"
        "\\vdots &amp; &amp; \\ddots &amp; 1 \\\\\n"
        "0 &amp; \\cdots &amp; 0 &amp; \\lambda\n"
        "\\end{bmatrix}\\]</div></pre><pre></pre><pre></pre></pre></div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert "<pre>" not in result
    assert "</pre>" not in result
    assert "\\[\\begin{bmatrix}" in result
    assert "\\end{bmatrix}\\]" in result


def test_pre_code_diagram_with_subscript_is_untouched():
    r"""Prose-math heuristics must not wrap variables like J_i inside <pre><code>."""
    html = (
        '<div><pre style="background-color: #1e1e1e;">'
        "<code>发射端(I/Q 通道) ➔ 🌟光纤信道(由数百个随机旋转的琼斯矩阵 J_i 串联) ➔ 接收端\n"
        "</code></pre></div>"
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_multiline_pre_code_with_subscript_is_untouched():
    r"""Variables on subsequent lines inside <pre><code> stay untouched."""
    html = "<pre><code>line 1\n矩阵 J_i 串联\n</code></pre>"
    assert _convert_dollar_to_mathjax(html) == html


# --- Unbalanced-brace fixing inside MathJax blocks ---


def test_extra_closing_brace_in_anki_mathjax_fixed():
    r"""Extra } inside <anki-mathjax> is removed."""
    html = "<anki-mathjax>E_{\\mathbf{p}}}</anki-mathjax>"
    result = _convert_dollar_to_mathjax(html)
    assert result == "<anki-mathjax>E_{\\mathbf{p}}</anki-mathjax>"


def test_extra_closing_brace_in_block_anki_mathjax_fixed():
    r"""Extra } in display <anki-mathjax block="true"> is removed."""
    html = '<anki-mathjax block="true">\\frac{1}{2E_{\\mathbf{p}}}} e^{-ip}</anki-mathjax>'
    result = _convert_dollar_to_mathjax(html)
    assert "\\frac{1}{2E_{\\mathbf{p}}} e^{-ip}" in result
    # Braces should now balance
    import re

    m = re.search(r"<anki-mathjax[^>]*>(.*?)</anki-mathjax>", result, re.DOTALL)
    content = m.group(1)
    assert content.count("{") == content.count("}")


def test_extra_closing_brace_in_backslash_square_fixed():
    r"""Extra } inside \[...\] is removed."""
    html = "\\[\\frac{a}{b}}\\]"
    result = _convert_dollar_to_mathjax(html)
    assert result == "\\[\\frac{a}{b}\\]"


def test_extra_closing_brace_in_backslash_paren_fixed():
    r"""Extra } inside \(...\) is removed."""
    html = "\\(E_{\\mathbf{p}}}\\)"
    result = _convert_dollar_to_mathjax(html)
    assert result == "\\(E_{\\mathbf{p}}\\)"


def test_missing_closing_brace_in_anki_mathjax_appended():
    r"""Missing } inside <anki-mathjax> is appended."""
    html = "<anki-mathjax>\\frac{a}{b</anki-mathjax>"
    result = _convert_dollar_to_mathjax(html)
    assert result == "<anki-mathjax>\\frac{a}{b}</anki-mathjax>"


def test_escaped_braces_not_counted():
    r"""Literal \{ and \} are display characters, not grouping — don't touch."""
    html = "<anki-mathjax>\\{a, b\\}</anki-mathjax>"
    result = _convert_dollar_to_mathjax(html)
    assert result == html  # unchanged — already balanced


def test_balanced_braces_untouched():
    r"""Already-balanced content is not modified."""
    html = "<anki-mathjax>\\frac{a}{b}</anki-mathjax>"
    result = _convert_dollar_to_mathjax(html)
    assert result == html


def test_user_wightman_card_braces_fixed():
    r"""The user's exact card: two blocks with extra } are fixed."""
    import re

    html = (
        '<anki-mathjax block="true">W(x-y) = \\int \\frac{d^3p}{(2\\pi)^3} '
        "\\frac{1}{2E_{\\mathbf{p}}}} e^{-ip \\cdot (x-y)}</anki-mathjax>"
        "<br>\u5176\u4e2d <anki-mathjax>p^0 = E_{\\mathbf{p}}} = "
        "\\sqrt{\\mathbf{p}^2 + m^2}</anki-mathjax>"
    )
    result = _convert_dollar_to_mathjax(html)
    for m in re.finditer(r"<anki-mathjax[^>]*>(.*?)</anki-mathjax>", result, re.DOTALL):
        content = m.group(1)
        assert content.count("{") == content.count("}"), f"Unbalanced: {content}"
    # Specific fix: the FOUR consecutive } (typo) are now THREE (correct)
    assert "\\mathbf{p}}}}" not in result


def test_brace_fix_idempotent():
    r"""Running brace fix twice gives the same result."""
    html = "<anki-mathjax>E_{\\mathbf{p}}}</anki-mathjax>"
    first = _convert_dollar_to_mathjax(html)
    second = _convert_dollar_to_mathjax(first)
    assert first == second


# --- Table conversion Tests ---


def test_table_conversion():
    r"""Ensure MathJax inside HTML tables converts correctly."""
    html = "<table><tr><td><anki-mathjax>W(x,y)</anki-mathjax></td><td>$x^2$</td></tr></table>"
    expected = (
        "<table><tr><td><anki-mathjax>W(x,y)</anki-mathjax></td><td>\\(x^2\\)</td></tr></table>"
    )
    assert _convert_dollar_to_mathjax(html) == expected


def test_autoclose_unclosed_mathjax_at_boundaries():
    r"""Ensure unclosed \( or \[ delimiters are auto-closed at structural HTML boundaries."""
    # Unclosed inline math in a table cell
    html = "<td>\\(1/(k_E^2+m^2)</td>"
    expected = "<td>\\(1/(k_E^2+m^2)\\)</td>"
    assert _convert_dollar_to_mathjax(html) == expected

    # Unclosed display math at the end of the field
    html2 = "\\[math block without end"
    expected2 = "\\[math block without end\\]"
    assert _convert_dollar_to_mathjax(html2) == expected2


def test_code_tag_latex_conversion():
    r"""LaTeX inside <code>...</code> tags on a CJK line is converted to \(...\)."""
    html = (
        "<li><b>发送方窗口变量约束:</b> 必须满足 <code>LastByteSent - SendBase \\le \\min(\\text{cwnd}, \\text{RcvWindow})</code>。"
        "其中 <code>SendBase</code> 为最早未被 ACK 确认的字节序号。</li>"
    )
    expected = (
        "<li><b>发送方窗口变量约束:</b> 必须满足 \\(LastByteSent - SendBase \\le \\min(\\text{cwnd}, \\text{RcvWindow})\\)。"
        "其中 <code>SendBase</code> 为最早未被 ACK 确认的字节序号。</li>"
    )
    assert _convert_dollar_to_mathjax(html) == expected


def test_bare_latex_min_max_commands():
    r"""\min, \max, \inf, \sup are recognized in BARE_LATEX_COMMAND_RE."""
    html = "$a \\min b$"
    assert _convert_dollar_to_mathjax(html) == "\\(a \\min b\\)"


def test_dollar_pair_tanh_inverse_converts():
    r"""Note 1790822060651: $\tanh^{-1}(x)$ — \tanh must match as its own
    command (\tan's word boundary cannot prefix-match it); otherwise the
    command is stripped, orphaning the ^ and tripping the dangling-^ guard."""
    html = (
        "<b>反双曲正切函数</b>（通常记作 \\(\\text{artanh}(x)\\) 或 "
        "$\\tanh^{-1}(x)$）就是 \\(\\tanh x\\) 的“逆运算”。"
    )
    expected = (
        "<b>反双曲正切函数</b>（通常记作 \\(\\text{artanh}(x)\\) 或 "
        "\\(\\tanh^{-1}(x)\\)）就是 \\(\\tanh x\\) 的“逆运算”。"
    )
    assert _convert_dollar_to_mathjax(html) == expected


def test_bare_hyperbolic_line_wrapped_as_block():
    r"""A bare line of hyperbolic-function LaTeX (no $ at all) wraps in \[...\]."""
    assert _convert_dollar_to_mathjax(r"\tanh^{-1}(x)") == "\\[\\tanh^{-1}(x)\\]"
    assert _convert_dollar_to_mathjax(r"\sinh x + \cosh x") == "\\[\\sinh x + \\cosh x\\]"


def test_mangled_mathjax_html_repair():
    r"""Mangled HTML tags inside/around MathJax (e.g. \varepsilon^* turned into <i>) are repaired."""
    html = (
        r"<b>电位移矢量</b>（Electric Displacement Field，符号 <anki-mathjax>\mathbf{D}</anki-mathjax>），"
        r"也叫<b>电通量密度</b>，是经典电磁学中的一个基本场量。"
        r"它正是复介电常数 <anki-mathjax>\varepsilon^<i></i></anki-mathjax><i> 定义中直接关联的矢量："
        r"<anki-mathjax>\mathbf{D} = \varepsilon^</anki-mathjax></i> \mathbf{E}。"
    )
    expected = (
        r"<b>电位移矢量</b>（Electric Displacement Field，符号 <anki-mathjax>\mathbf{D}</anki-mathjax>），"
        r"也叫<b>电通量密度</b>，是经典电磁学中的一个基本场量。"
        r"它正是复介电常数 <anki-mathjax>\varepsilon^*</anki-mathjax> 定义中直接关联的矢量："
        r"<anki-mathjax>\mathbf{D} = \varepsilon^* \mathbf{E}</anki-mathjax>。"
    )
    assert _convert_dollar_to_mathjax(html) == expected


def test_mangled_mathjax_delim_repair():
    r"""Mangled HTML tags in \(...\) delimiters are also repaired cleanly."""
    html = r"\(x^<i>\)<i> text \(\mathbf{y} = z^\)</i> \mathbf{w}"
    expected = r"\(x^*\) text \(\mathbf{y} = z^* \mathbf{w}\)"
    assert _convert_dollar_to_mathjax(html) == expected


def test_shuffled_text_label_repair():
    r"""Note 1792128113147: delimiters shuffled around \text{CJK} labels —
    \(2\text\){横\(+ 1\text{}\)纵} reassembles to \(2\text{横} + 1\text{纵}\)."""
    html = "<div>拥有 \\(2\\text\\){横\\(+ 1\\text{}\\)纵} = \\(\\mathbf{3}\\) 个。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "\\(2\\text{横} + 1\\text{纵}\\)" in result


def test_shuffled_text_label_idempotent():
    r"""The reassembled block must not be re-mangled on a second pass."""
    html = "<div>拥有 \\(2\\text\\){横\\(+ 1\\text{}\\)纵} = \\(\\mathbf{3}\\) 个。</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_split_matrix_env_wrapped_tail_repair():
    r"""Note 1792128248107: \\ row break pushed outside the math —
    \(\Phi = \begin{pmatrix} \phi^+\) \\ \(\phi^0 \end{pmatrix}\) reassembles."""
    html = (
        "<div>场 \\(\\Phi = \\begin{pmatrix} \\phi^+\\) \\\\ \\(\\phi^0 \\end{pmatrix}\\)。</div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert "\\(\\Phi = \\begin{pmatrix} \\phi^+ \\\\ \\phi^0 \\end{pmatrix}\\)" in result


def test_split_matrix_env_bare_tail_repair():
    r"""The tail may also be bare: \(…\begin{pmatrix} 0\) \\ v \end{pmatrix} reassembles."""
    html = (
        "<div>真空期望 \\(\\langle \\Phi \\rangle = \\frac{1}{\\sqrt{2}}"
        "\\begin{pmatrix} 0\\) \\\\ v \\end{pmatrix}（见下文）。</div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert (
        "\\(\\langle \\Phi \\rangle = \\frac{1}{\\sqrt{2}}\\begin{pmatrix} 0 \\\\ v \\end{pmatrix}\\)"
        in result
    )
    assert "（见下文）" in result


def test_split_matrix_env_idempotent():
    r"""The reassembled matrix blocks must not be re-split on a second pass."""
    html = (
        "<div>\\(\\Phi = \\begin{pmatrix} \\phi^+\\) \\\\ \\(\\phi^0 \\end{pmatrix}\\)"
        "及 \\(\\begin{pmatrix} 0\\) \\\\ v \\end{pmatrix}。</div>"
    )
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


# --- Foreign span-placeholder junk (e.g. "[span_3](start_span)") ---
# An external annotation tool splices placeholder tokens into a formula and
# leaves the delimiters stranded. Conversion cannot safely reconstruct the
# intended math around them, and would otherwise mangle the shards further —
# such segments pass through untouched and need a manual card repair.


def test_span_placeholder_segment_passthrough():
    r"""Note 1792128902298: [span_3](start_span)/[span_3](end_span) junk strands
    the \[\] delimiters — the segment must pass through byte-identical."""
    html = (
        "<div>量子化整数 \\nu 实际上就是能带的第一陈数之和："
        "\\nu [span_3](start_span)= \\sum_{n \\in \\[span_3](end_span)"
        "text{occ} C_n。IQHE 中朗道能级。\\]</div>"
    )
    assert _convert_dollar_to_mathjax(html) == html


def test_span_placeholder_passthrough_idempotent():
    r"""A second pass over the untouched segment must be a no-op."""
    html = (
        "<div>量子化整数 \\nu 实际上就是能带的第一陈数之和："
        "\\nu [span_3](start_span)= \\sum_{n \\in \\[span_3](end_span)"
        "text{occ} C_n。IQHE 中朗道能级。\\]</div>"
    )
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_span_placeholder_in_command_stripped():
    r"""Note 1792129049988: junk spliced INSIDE a command name —
    \tex[span_5](start_span)t{th} — is dejunked to \text{th}; the surrounding
    \(…\) block is otherwise intact."""
    html = "<div>即使在高温稀薄极限（\\(n\\lambda_{\\tex[span_5](start_span)t{th}}^3 \\ll 1\\)）下</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "\\lambda_{\\text{th}}^3 \\ll 1" in result
    assert "[span_5]" not in result


def test_span_placeholder_in_command_idempotent():
    r"""The dejunked command must be stable on a second pass."""
    html = "<div>即使在高温稀薄极限（\\(n\\lambda_{\\tex[span_5](start_span)t{th}}^3 \\ll 1\\)）下</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_span_placeholder_space_flanked_kept():
    r"""Junk flanked by whitespace (note 1792128902298's shape) separates real
    formula pieces — it must NOT be stripped."""
    html = (
        "<div>量子化整数 \\nu 实际上就是能带的第一陈数之和："
        "\\nu [span_3](start_span)= \\sum_{n \\in \\[span_3](end_span)"
        "text{occ} C_n。IQHE 中朗道能级。\\]</div>"
    )
    assert "[span_3](start_span)= \\sum" in _convert_dollar_to_mathjax(html)


def test_bare_matrix_env_in_cjk_prose_wrapped():
    r"""Note 1792129714645: a bare \begin{pmatrix}…\end{pmatrix} block embedded
    in CJK prose (with &amp; entities) wraps wholesale in \(…\)."""
    html = (
        "<div>矩阵退化为若尔当块 \\begin{pmatrix} E_{\\text{EP}} &amp; 1 \\\\ "
        "0 &amp; E_{\\text{EP}} \\end{pmatrix}，本征向量系</div>"
    )
    result = _convert_dollar_to_mathjax(html)
    assert (
        "\\(\\begin{pmatrix} E_{\\text{EP}} &amp; 1 \\\\ "
        "0 &amp; E_{\\text{EP}} \\end{pmatrix}\\)" in result
    )


def test_bare_matrix_env_idempotent():
    r"""The wrapped environment must not be double-wrapped on a second pass."""
    html = (
        "<div>矩阵退化为若尔当块 \\begin{pmatrix} E_{\\text{EP}} &amp; 1 \\\\ "
        "0 &amp; E_{\\text{EP}} \\end{pmatrix}，本征向量系</div>"
    )
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_env_inside_existing_display_not_rewrapped():
    r"""A pmatrix already inside \[…\] is legitimate — it must stay untouched."""
    html = "<div>\\[\\begin{pmatrix} a &amp; b \\\\ c &amp; d \\end{pmatrix}\\]</div>"
    assert _convert_dollar_to_mathjax(html) == html


def test_env_with_cjk_body_not_wrapped():
    r"""A whitelisted environment whose body contains raw CJK is not math —
    hands off."""
    html = "<div>说明 \\begin{cases} 中文内容 \\end{cases} 见上</div>"
    once = _convert_dollar_to_mathjax(html)
    assert "\\begin{cases} 中文内容 \\end{cases}" in once
    assert _convert_dollar_to_mathjax(once) == once


def test_cases_missing_row_separator_repaired():
    r"""Note 1780026523619: the \\ row separator between the two cases rows was
    lost — 1 & i = j 0 & i \neq j reassembles to 1 & i = j \\ 0 & i \neq j."""
    html = "<div>\\[\\delta_{ij} = \\begin{cases} 1 &amp; i = j 0 &amp; i \\neq j \\end{cases}\\]</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "1 &amp; i = j \\\\ 0 &amp; i \\neq j" in result


def test_cases_missing_row_separator_idempotent():
    r"""The reassembled cases must not be re-split on a second pass."""
    html = "<div>\\[\\delta_{ij} = \\begin{cases} 1 &amp; i = j 0 &amp; i \\neq j \\end{cases}\\]</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cases_intact_not_modified():
    r"""A cases with its \\ separator intact is legitimate — untouched."""
    html = "<div>\\[\\delta_{ij} = \\begin{cases} 1 &amp; i = j \\\\ 0 &amp; i \\neq j \\end{cases}\\]</div>"
    assert _convert_dollar_to_mathjax(html) == html


def test_cases_three_cells_nonnumeric_tail_kept():
    r"""Three cells whose middle does NOT end in a bare number are not the
    missing-separator shape — hands off."""
    html = "<div>\\[f(x) = \\begin{cases} a &amp; x \\in A \\text{ or } x \\in B &amp; c \\end{cases}\\]</div>"
    assert _convert_dollar_to_mathjax(html) == html


def test_signed_standalone_greek_wrapped():
    r"""Note 1792128580851: a signed standalone Greek (-\pi, +\pi) is still a
    standalone symbol — the leading sign broke the fullmatch guard."""
    html = "<div>当 k 从 -\\pi 走到 +\\pi（绕圆周 \\(S^1\\) 一圈）</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "\\(-\\pi\\)" in result
    assert "\\(+\\pi\\)" in result


def test_signed_standalone_greek_english_line():
    r"""The same sign guard applies on non-CJK prose lines."""
    html = "<div>ranges from -\\pi to +\\pi around the circle</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "\\(-\\pi\\)" in result
    assert "\\(+\\pi\\)" in result


def test_signed_standalone_greek_idempotent():
    r"""The wrapped signed symbols must be stable on a second pass."""
    html = "<div>当 k 从 -\\pi 走到 +\\pi（绕圆周 \\(S^1\\) 一圈）</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_half_bracketed_interval_merged():
    r"""Note 1792129098534: the interval opener was left outside the block —
    \gamma \in [\(1, \infty)\) merges into \(\gamma \in [1, \infty)\)."""
    html = "<div>对洛伦兹因子 \\gamma \\in [\\(1, \\infty)\\) 的概率密度分布为：</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "\\(\\gamma \\in [1, \\infty)\\)" in result


def test_half_bracketed_interval_idempotent():
    r"""The merged interval must not be re-split on a second pass."""
    html = "<div>对洛伦兹因子 \\gamma \\in [\\(1, \\infty)\\) 的概率密度分布为：</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_half_bracketed_interval_cjk_block_kept():
    r"""A [ directly before a block whose content is prose (not an interval)
    is not this shape — hands off."""
    html = "<div>见注[\\(详见前文\\)]所述</div>"
    once = _convert_dollar_to_mathjax(html)
    assert "[\\(详见前文\\)]" in once
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_odot_wrapped():
    r"""Note 1792130239291: \odot (and the o-operator family \otimes, \oplus,
    \ominus, \oslash, \circledast) stands alone in CJK prose — whitelisted
    like \cdot."""
    html = "<div>其中 \\odot 表示逐元素哈达玛积。</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "\\(\\odot\\) 表示逐元素" in result


def test_cjk_prose_odot_idempotent():
    r"""The wrapped operator must not be re-wrapped on a second pass."""
    html = "<div>其中 \\odot 表示逐元素哈达玛积。</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_shuffled_arrow_operand_repair():
    r"""Note 1792128952512: A\(\toA 或 B\)\to\)B — arrow operands shuffled out
    of two inline blocks reassemble to A\(\to\)A 或 B\(\to\)B."""
    html = "<div>电子沿同种子晶格（A\\(\\toA 或 B\\)\\to\\)B）次近邻跃迁</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "\\(\\to\\)A 或 B\\(\\to\\)B" in result


def test_shuffled_arrow_operand_idempotent():
    r"""The reassembled arrow pair must not be re-shuffled on a second pass."""
    html = "<div>电子沿同种子晶格（A\\(\\toA 或 B\\)\\to\\)B）次近邻跃迁</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_shuffled_arrow_operand_no_closer_repair():
    r"""Variant without the first closer: A\(\toA 或 B\to\)B (current stored
    bytes of note 1792128952512) reassembles to A\(\to\)A 或 B\(\to\)B."""
    html = "<div>电子沿同种子晶格（A\\(\\toA 或 B\\to\\)B）次近邻跃迁</div>"
    result = _convert_dollar_to_mathjax(html)
    assert "\\(\\to\\)A 或 B\\(\\to\\)B" in result


def test_shuffled_arrow_operand_no_closer_idempotent():
    r"""The no-closer variant must also be stable on a second pass."""
    html = "<div>电子沿同种子晶格（A\\(\\toA 或 B\\to\\)B）次近邻跃迁</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_arrow_chain_with_commands_not_split():
    r"""A legitimate single-block arrow chain with CJK \text labels must not
    be split by the no-closer variant of the repair."""
    html = "<div>映射 \\(\\text{甲} \\to \\text{乙} \\to \\text{丙}\\) 成立</div>"
    once = _convert_dollar_to_mathjax(html)
    assert "\\(\\text{甲} \\to \\text{乙} \\to \\text{丙}\\)" in once
    assert _convert_dollar_to_mathjax(once) == once


# --- Italicized stars inside an unconverted $...$ / $$...$$ pair ---
# The rich-text editor turns a '*' after ^ or _ into <i>...</i> markup
# (c_1^*, c_2^* → c_1^<i>, c_2^</i>), and the resulting tags trip the
# "a formula never spans HTML tags" guard — restore the stars first.


def test_italicized_star_in_double_dollar_pair():
    r"""Note 1788926630773: $$ \langle\psi| = (c_1^<i>, c_2^</i>, \dots) $$
    — the <i> tags are italicized conjugate stars, not prose markup."""
    html = "$$ \\langle\\psi| = (c_1^<i>, c_2^</i>, \\dots) $$"
    expected = "\\[\\langle\\psi| = (c_1^*, c_2^*, \\dots)\\]"
    assert _convert_dollar_to_mathjax(html) == expected


def test_italicized_star_in_pmatrix_pair():
    r"""Note 1788926661940: outer-product formula — mangled stars in the row
    vector, intact stars and a pmatrix environment elsewhere."""
    html = (
        "$$ \\begin{pmatrix} c_1 \\\\ c_2 \\end{pmatrix} \\times (c_1^<i>, c_2^</i>)"
        " = \\begin{pmatrix} c_1 c_1^* &amp; c_1 c_2^* \\\\"
        " c_2 c_1^* &amp; c_2 c_2^* \\end{pmatrix} $$"
    )
    expected = (
        "\\[\\begin{pmatrix} c_1 \\\\ c_2 \\end{pmatrix} \\times (c_1^*, c_2^*)"
        " = \\begin{pmatrix} c_1 c_1^* &amp; c_1 c_2^* \\\\"
        " c_2 c_1^* &amp; c_2 c_2^* \\end{pmatrix}\\]"
    )
    assert _convert_dollar_to_mathjax(html) == expected


def test_italicized_star_inline_pair():
    r"""Inline $...$ with an italicized conjugate star also converts."""
    assert _convert_dollar_to_mathjax("$x_1^<i>$ and $x_2^</i>$ done") == (
        "\\(x_1^*\\) and \\(x_2^*\\) done"
    )


def test_italicized_star_idempotent():
    r"""Re-running the converter on the restored output changes nothing."""
    html = "$$ \\langle\\psi| = (c_1^<i>, c_2^</i>, \\dots) $$"
    first = _convert_dollar_to_mathjax(html)
    second = _convert_dollar_to_mathjax(first)
    assert first == second


def test_plain_italic_in_dollar_pair_not_math():
    r"""An <i> tag NOT adjacent to ^/_ is real prose markup — the pair stays."""
    html = "$x <i>y</i>$"
    assert _convert_dollar_to_mathjax(html) == html


# --- Subscript and Greek LaTeX Command Tests (e.g. \beta_j) ---


def test_subscript_latex_commands_dollar_conversion():
    r"""LaTeX commands with underscore subscripts ($...$) must convert to \(...\)."""
    assert _convert_dollar_to_mathjax(r"$\beta_j$") == r"\(\beta_j\)"
    assert _convert_dollar_to_mathjax(r"$\beta_{j}$") == r"\(\beta_{j}\)"
    assert _convert_dollar_to_mathjax(r"$\sum_i x_i$") == r"\(\sum_i x_i\)"
    assert _convert_dollar_to_mathjax(r"$\alpha_1 + \beta_j = 1$") == r"\(\alpha_1 + \beta_j = 1\)"


def test_bare_subscript_latex_line_conversion():
    r"""A bare line consisting of LaTeX commands with subscripts wraps in \[...\]."""
    assert _convert_dollar_to_mathjax(r"<div>\beta_j</div>") == r"<div>\[\beta_j\]</div>"
    assert _convert_dollar_to_mathjax(r"\beta_{j}") == r"\[\beta_{j}\]"
    assert (
        _convert_dollar_to_mathjax(r"\sum_{j=1}^{p} \beta_j^2") == r"\[\sum_{j=1}^{p} \beta_j^2\]"
    )


def test_subscript_latex_table_cell_conversion():
    r"""Table cell containing bare \beta_j is wrapped in \[...\]."""
    html = '<tr><td style="border: 1px solid #ccc;">\\beta_j</td></tr>'
    expected = '<tr><td style="border: 1px solid #ccc;">\\[\\beta_j\\]</td></tr>'
    assert _convert_dollar_to_mathjax(html) == expected


def test_subscript_latex_code_tag_conversion():
    r"""<code>\beta_j</code> is converted to inline MathJax \(...\)."""
    assert _convert_dollar_to_mathjax(r"<code>\beta_j</code>") == r"\(\beta_j\)"


def test_embedded_subscript_latex_conversion():
    r"""Embedded \beta_j in English prose is wrapped inline in \(...\)."""
    html = r"where \beta_j is the regression coefficient"
    expected = r"where \(\beta_j\) is the regression coefficient"
    assert _convert_dollar_to_mathjax(html) == expected


# --- Text-mode escapes: Anki's MathJax drops the textmacros extension ---
# Anki's MathJax config removes the `textmacros` package, so the contents of
# \text{...} and friends are emitted literally: \text{C4\_mine} renders as
# "C4\_mine" (visible backslash) instead of "C4_mine". Splitting the group at
# each \_ keeps the underscore in math mode, which renders identically with
# or without textmacros.


def test_text_mode_underscore_is_split():
    r"""Note 1797179572367: \text{C4\_mine} must not show a literal backslash."""
    assert (
        _convert_dollar_to_mathjax(r"\(v_{\text{C4\_mine}}\)") == r"\(v_{\text{C4}\_\text{mine}}\)"
    )


def test_text_mode_underscore_splits_all_occurrences():
    r"""Every \_ inside one text group is split, not just the first."""
    assert _convert_dollar_to_mathjax(r"\(\text{a\_b\_c}\)") == r"\(\text{a}\_\text{b}\_\text{c}\)"


def test_text_mode_underscore_splits_other_text_commands():
    r"""\textbf/\textit/... carry the same text-mode limitation."""
    html = r"\(\textbf{a\_b} + \textit{c\_d} + \texttt{e\_f}\)"
    expected = r"\(\textbf{a}\_\textbf{b} + \textit{c}\_\textit{d} + \texttt{e}\_\texttt{f}\)"
    assert _convert_dollar_to_mathjax(html) == expected


def test_text_mode_underscore_at_group_edges():
    r"""Leading/trailing/only underscores leave no empty \text{} groups."""
    html = r"\(\text{\_x} + \text{y\_} + \text{\_}\)"
    expected = r"\(\_\text{x} + \text{y}\_ + \_\)"
    assert _convert_dollar_to_mathjax(html) == expected


def test_text_mode_underscore_inside_anki_mathjax_tag():
    r"""The repair applies to already-converted <anki-mathjax> blocks too."""
    assert (
        _convert_dollar_to_mathjax(r"<anki-mathjax>v_{\text{C4\_mine}}</anki-mathjax>")
        == r"<anki-mathjax>v_{\text{C4}\_\text{mine}}</anki-mathjax>"
    )


def test_text_mode_underscore_outside_math_untouched():
    r"""Prose and math-mode underscores are not text-mode escapes."""
    html = r"see \text{a\_b} and \(x\_1\) here"
    assert _convert_dollar_to_mathjax(html) == html


def test_text_mode_underscore_split_is_idempotent():
    r"""The rewritten form contains no \_ inside a text group anymore."""
    html = r"\(v_{\text{C4\_mine}}\)"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_text_mode_underscore_split_from_dollar_pair():
    r"""A $...$ pair with \text{A\_B} converts and splits in one pass."""
    assert (
        _convert_dollar_to_mathjax(r"direction $v_{\text{C4\_mine}}$ here")
        == r"direction \(v_{\text{C4}\_\text{mine}}\) here"
    )


# --- HTML-escaped inequalities (&lt;, &gt;) in CJK prose ---


def test_cjk_prose_sum_hat_mu_gt_zero_wrapped():
    r"""Note 1797744561541: bare \sum \hat{\mu}_i &gt; 0 in CJK prose wraps inline."""
    html = r"通常只说明大家的主观估计胜率满足 \sum \hat{\mu}_i &gt; 0（即共同高估了自己）。"
    expected = r"通常只说明大家的主观估计胜率满足 \(\sum \hat{\mu}_i &gt; 0\)（即共同高估了自己）。"
    assert _convert_dollar_to_mathjax(html) == expected


def test_cjk_prose_mu_inequalities_wrapped():
    r"""Note 1797744580634: bare \mu &gt; 0 and \hat{\mu} &gt; \mu in CJK prose wrap inline."""
    assert (
        _convert_dollar_to_mathjax(r"<div>已知真实正胜率 \mu &gt; 0</div>")
        == r"<div>已知真实正胜率 \(\mu &gt; 0\)</div>"
    )
    assert (
        _convert_dollar_to_mathjax(r"<div>多数人误判 \hat{\mu} &gt; \mu，掉入双倍凯利拖累</div>")
        == r"<div>多数人误判 \(\hat{\mu} &gt; \mu\)，掉入双倍凯利拖累</div>"
    )


def test_cjk_prose_bare_symbol_lt_symbol_wrapped():
    r"""Bare \mu &lt; \nu with no digits or braces wraps inline via &lt; relation."""
    html = r"<div>满足 \mu &lt; \nu 时收敛</div>"
    assert _convert_dollar_to_mathjax(html) == r"<div>满足 \(\mu &lt; \nu\) 时收敛</div>"


def test_cjk_prose_html_escaped_inequality_idempotent():
    r"""Wrapped &gt; / &lt; formulas stay unchanged on a second pass."""
    html = r"通常只说明大家的主观估计胜率满足 \sum \hat{\mu}_i &gt; 0（即共同高估了自己）。"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_amp_entity_still_rejected():
    r"""Non-comparison HTML entities like &amp; still disqualify self-contained math."""
    html = r"<div>这里 \alpha &amp; \beta 不是不等式</div>"
    assert _convert_dollar_to_mathjax(html) == html


# --- CJK prose bare math containing \text{CJK} (note 1797745118563) ---


def test_cjk_prose_bare_math_with_cjk_text_group_wrapped_whole():
    r"""Note 1797745118563: \mathbb{P}(X \gt \text{基准}) wraps as one block
    instead of splitting inside \text{...} into broken \(\mathbb{P}(\)."""
    html = r"<div>本质上就是最大化 \mathbb{P}(X \gt \text{基准}) 的游戏。</div>"
    expected = r"<div>本质上就是最大化 \(\mathbb{P}(X \gt \text{基准})\) 的游戏。</div>"
    assert _convert_dollar_to_mathjax(html) == expected


def test_cjk_prose_bare_math_with_cjk_text_group_idempotent():
    r"""Wrapped \mathbb{P}(X \gt \text{基准}) stays unchanged on a second pass."""
    html = r"<div>本质上就是最大化 \mathbb{P}(X \gt \text{基准}) 的游戏。</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_fallback_does_not_wrap_unbalanced_paren():
    r"""Fallback embedded-run wrapping must not produce invalid \(\cmd(\)."""
    html = r"<div>例如 \mathbb{P}(some long prose) 结束</div>"
    result = _convert_dollar_to_mathjax(html)
    assert r"\(\mathbb{P}(\)" not in result


# --- CJK prose binary arithmetic expressions (\mu - r, note 1797745028286) ---


def test_cjk_prose_mu_minus_r_wrapped():
    r"""Note 1797745028286: bare \mu - r in CJK prose wraps inline."""
    html = r"<div>其中 \mu - r 为预期超额收益，\(\sigma^2\) 为方差。</div>"
    expected = r"<div>其中 \(\mu - r\) 为预期超额收益，\(\sigma^2\) 为方差。</div>"
    assert _convert_dollar_to_mathjax(html) == expected


def test_cjk_prose_mu_minus_r_idempotent():
    r"""Wrapped \mu - r stays unchanged on a second pass."""
    html = r"<div>其中 \mu - r 为预期超额收益，\(\sigma^2\) 为方差。</div>"
    once = _convert_dollar_to_mathjax(html)
    assert _convert_dollar_to_mathjax(once) == once


def test_cjk_prose_hyphenated_short_word_not_arithmetic():
    r"""A hyphen without spaces (\alpha-ray) is not treated as subtraction."""
    html = r"<div>发射 \alpha-ray 粒子</div>"
    assert _convert_dollar_to_mathjax(html) == r"<div>发射 \(\alpha\)-ray 粒子</div>"


def test_convert_block_mathjax_whitespace():
    assert _convert_dollar_to_mathjax("$$   $$") == "$$   $$"
    assert _convert_dollar_to_mathjax("$$\n\t$$") == "$$\n\t$$"
