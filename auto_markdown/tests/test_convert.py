"""Tests for auto_markdown.core — markdown-to-HTML field transform.

Fixtures are structure-faithful synthetics derived from the real LDG card
field dump (tools/dump_field.py '为什么 LDG 有助于延迟隐藏？').
"""

from __future__ import annotations

from auto_markdown.core import convert_markdown_field

# ---------------------------------------------------------------------------
# Headings
# ---------------------------------------------------------------------------


def test_h4_heading():
    html = '#### This is a heading'
    assert convert_markdown_field(html) == '<h4>This is a heading</h4>'


def test_h1_through_h6():
    for level in range(1, 7):
        prefix = '#' * level
        html = f'{prefix} Heading {level}'
        assert convert_markdown_field(html) == f'<h{level}>Heading {level}</h{level}>'


def test_heading_with_emoji_number():
    """Real pattern from the LDG card: #### ① description."""
    html = '#### ① 在本地访存时，它是"更智能"的加载'
    expected = '<h4>① 在本地访存时，它是"更智能"的加载</h4>'
    assert convert_markdown_field(html) == expected


def test_heading_not_converted_if_no_space():
    """####nospace should NOT become a heading (standard markdown requires space)."""
    html = '####nospace'
    assert convert_markdown_field(html) == '####nospace'


# ---------------------------------------------------------------------------
# Bold
# ---------------------------------------------------------------------------


def test_bold_double_asterisk():
    html = 'This is **bold** text'
    expected = 'This is <b>bold</b> text'
    assert convert_markdown_field(html) == expected


def test_bold_multiple():
    html = '**first** and **second**'
    expected = '<b>first</b> and <b>second</b>'
    assert convert_markdown_field(html) == expected


def test_bold_with_inline_code():
    """Real pattern: **`LDG` 让...** — bold wrapping code."""
    html = '**`LDG` 让"远端内存访问"在软件和指令层面看起来和本地全局加载没有任何区别**'
    result = convert_markdown_field(html)
    assert '<b>' in result
    assert '<code>LDG</code>' in result
    assert '</b>' in result


# ---------------------------------------------------------------------------
# Italic
# ---------------------------------------------------------------------------


def test_italic_single_asterisk():
    html = 'This is *italic* text'
    expected = 'This is <i>italic</i> text'
    assert convert_markdown_field(html) == expected


def test_italic_cjk_content():
    html = '这是 *重点* 内容'
    expected = '这是 <i>重点</i> 内容'
    assert convert_markdown_field(html) == expected


def test_italic_cjk_without_surrounding_spaces():
    html = '它对*特定某一种*数据形态的预测概率很低。'
    expected = '它对<i>特定某一种</i>数据形态的预测概率很低。'
    assert convert_markdown_field(html) == expected


def test_identifier_star_not_italic():
    """Real pattern: C*-代数 — a star attached to an identifier is the
    adjoint/star operator, not an emphasis delimiter."""
    html = 'C*-代数 (C-star Algebra / C星代数)'
    assert convert_markdown_field(html) == html


def test_star_after_space_not_italic():
    """Real pattern: （记为 *）— emphasis content cannot end in whitespace,
    so this star cannot close and stays literal."""
    html = '配备了一个“对合运算”（记为 *）。'
    assert convert_markdown_field(html) == html


def test_multiplication_stars_not_italic():
    html = '卷积定义为 f*g，其中 a*b 是乘积'
    assert convert_markdown_field(html) == html


def test_ruby_annotation_stars_not_italic():
    """Real pattern (note 1603692412205): <rt>*</rt> is a furigana
    placeholder for an unknown reading — emphasis content never spans
    HTML tags."""
    html = '<div><ruby>揉<rt>*</rt></ruby><ruby>眼睛<rt>がんせい</rt></ruby><ruby>解<rt>かい</rt></ruby><ruby>困<rt>こま</rt></ruby>。</div>'
    assert convert_markdown_field(html) == html


def test_italic_never_spans_tags():
    """Real card (note 1788318106323): stars separated by HTML markup are
    literal, even with several on one line, and glued headings split cleanly."""
    html = '&nbsp;&nbsp;&nbsp; *&nbsp;&nbsp; <b>优势</b>：说明<h3>标题</h3>*&nbsp;&nbsp; 后续'
    expected = '<ul><li><b>优势</b>：说明</li></ul><h3>标题</h3><ul><li>后续</li></ul>'
    out = convert_markdown_field(html)
    assert out == expected
    assert '<i>' not in out
    assert convert_markdown_field(out) == out


def test_italic_never_spans_inline_tags():
    """Single stars separated by an inline HTML tag stay literal."""
    html = '说明 *前段<span>标签</span>后段* 结束'
    assert convert_markdown_field(html) == html


def test_italic_wrapping_bold_and_inline_code_raw():
    """Italic span containing **bold** and `code` converts outer *...* too."""
    html = (
        '&nbsp;&nbsp; *(在 Hive 中通常细分为：普通 **UDF** [一行进一行出]、'
        '**UDAF** [UD Aggregate F 多行聚合为一行，类似 `SUM`]、'
        '**UDTF** [UD Table F 一行拆分为多行])*。'
    )
    expected = (
        '&nbsp;&nbsp; <i>(在 Hive 中通常细分为：普通 <b>UDF</b> [一行进一行出]、'
        '<b>UDAF</b> [UD Aggregate F 多行聚合为一行，类似 <code>SUM</code>]、'
        '<b>UDTF</b> [UD Table F 一行拆分为多行])</i>。'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_italic_wrapping_bold_and_inline_code_intermediate_real_card():
    """Real card (note 1740715855938): prior pass converted <b> and <code>
    inside *...* and left the outer *...* unconverted; re-running repairs it."""
    html = (
        '&nbsp; &nbsp;在 Hive、Pig 或 Spark 等数据框架中，当内置函数无法满足特定业务需求'
        '（如解析自定义格式日志、脱敏加密、调用特定数学/NLP 算法）时，允许开发者用 Java、Python '
        '等语言自己编写逻辑函数，并将其“嵌入”到 HiveQL 或 Pig 脚本中像原生函数一样调用。<br>'
        '&nbsp;&nbsp; *(在 Hive 中通常细分为：普通 <b>UDF</b> [一行进一行出]、'
        '<b>UDAF</b> [UD Aggregate F 多行聚合为一行，类似 <code>SUM</code>]、'
        '<b>UDTF</b> [UD Table F 一行拆分为多行])*。'
    )
    expected = (
        '&nbsp; &nbsp;在 Hive、Pig 或 Spark 等数据框架中，当内置函数无法满足特定业务需求'
        '（如解析自定义格式日志、脱敏加密、调用特定数学/NLP 算法）时，允许开发者用 Java、Python '
        '等语言自己编写逻辑函数，并将其“嵌入”到 HiveQL 或 Pig 脚本中像原生函数一样调用。<br>'
        '&nbsp;&nbsp; <i>(在 Hive 中通常细分为：普通 <b>UDF</b> [一行进一行出]、'
        '<b>UDAF</b> [UD Aggregate F 多行聚合为一行，类似 <code>SUM</code>]、'
        '<b>UDTF</b> [UD Table F 一行拆分为多行])</i>。'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_italic_wrapping_only_bold():
    """Real pattern (note 1612595437437): *<b>...</b>* converts to <i><b>...</b></i>."""
    html = '*<b>fap fap fap</b>*'
    expected = '<i><b>fap fap fap</b></i>'
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_italic_with_star_inside_inline_code():
    """Stars inside `code` or <code>...</code> do not close or pair with outer *...*."""
    assert convert_markdown_field('*use `a*b` here*') == '<i>use <code>a*b</code> here</i>'
    code_stars = '<code>*anyopaque</code> 对应 C 的 <code>void*</code>'
    assert convert_markdown_field(code_stars) == code_stars


def test_italic_inside_bold_preserved():
    """**bold *italic* bold** still converts the inner italic span."""
    assert convert_markdown_field('**bold *italic* bold**') == '<b>bold <i>italic</i> bold</b>'


def test_italic_never_crosses_unbalanced_bold_tags():
    """Stars inside or crossing unbalanced <b> tags stay literal."""
    unbalanced = '<b>*foo</b> and <b>bar*</b>'
    assert convert_markdown_field(unbalanced) == unbalanced
    trailing_stars = '<b>A*</b> and <b>B*</b>'
    assert convert_markdown_field(trailing_stars) == trailing_stars
    mangled_bold_italic = '<b>*First</b>*: prose between <b>*Second</b>* items'
    assert convert_markdown_field(mangled_bold_italic) == mangled_bold_italic


def test_bold_inner_star_not_italic():
    """Real pattern: **核心法则（C*恒等式）** — the inner star survives bold."""
    html = '**核心法则（C*恒等式）**：对于任何元素'
    expected = '<b>核心法则（C*恒等式）</b>：对于任何元素'
    assert convert_markdown_field(html) == expected


def test_cstar_bullet_field_not_mangled():
    """Real card (note 1791768988191): bullet lines containing C*-代数 and
    记为 * — the stars are math notation, not emphasis markers."""
    html = (
        '*&nbsp;&nbsp; **概念**：配备了一个“对合运算”（记为 *）。<br>'
        '*&nbsp;&nbsp; **核心法则（C*恒等式）**：必须满足 \\(x^*x\\)。<br>'
        '*&nbsp;&nbsp; **意义**：任何抽象的 C*-代数都可以具体化。'
    )
    out = convert_markdown_field(html)
    assert '<i>' not in out
    assert out.count('<li>') == 3
    assert 'C*-代数' in out


# ---------------------------------------------------------------------------
# Inline code
# ---------------------------------------------------------------------------


def test_inline_code():
    html = 'Use `LDG` for read-only data'
    expected = 'Use <code>LDG</code> for read-only data'
    assert convert_markdown_field(html) == expected


def test_inline_code_multiple():
    html = '`LDG` and `LD` instructions'
    expected = '<code>LDG</code> and <code>LD</code> instructions'
    assert convert_markdown_field(html) == expected


def test_inline_code_with_brackets():
    """Real pattern: `LDG [remote_addr]`."""
    html = '执行一条 `LDG [remote_addr]` 指令时'
    expected = '执行一条 <code>LDG [remote_addr]</code> 指令时'
    assert convert_markdown_field(html) == expected


# ---------------------------------------------------------------------------
# Unordered lists
# ---------------------------------------------------------------------------


def test_unordered_list_single():
    html = '- List item'
    expected = '<ul><li>List item</li></ul>'
    assert convert_markdown_field(html) == expected


def test_unordered_list_multiple_br():
    """Multiple list items separated by <br>."""
    html = '- First item<br>- Second item<br>- Third item'
    expected = '<ul><li>First item</li><li>Second item</li><li>Third item</li></ul>'
    assert convert_markdown_field(html) == expected


def test_unordered_list_with_inline_formatting():
    """Real pattern: list items containing bold and code."""
    html = '- 当 warp 执行一条 `LDG [remote_addr]` 指令时，LSU 会先查本地 TLB。'
    result = convert_markdown_field(html)
    assert '<ul><li>' in result
    assert '<code>LDG [remote_addr]</code>' in result
    assert '</li></ul>' in result


def test_unordered_list_asterisk_bullets():
    """* is a standard markdown bullet marker, same as -."""
    html = '* First<br>* Second'
    expected = '<ul><li>First</li><li>Second</li></ul>'
    assert convert_markdown_field(html) == expected


def test_unordered_list_asterisk_nbsp_indent():
    """Anki's editor stores the spaces after the marker as &nbsp; entities."""
    html = '*&nbsp;&nbsp; **概念**：代数'
    expected = '<ul><li><b>概念</b>：代数</li></ul>'
    assert convert_markdown_field(html) == expected


def test_unordered_list_nbsp_before_marker():
    html = (
        '&nbsp; * <b>复杂模型</b>：它对*特定某一种*数据形态。 <br>'
        '&nbsp; * <b>简单模型</b>：参数少。'
    )
    expected = (
        '<ul><li><b>复杂模型</b>：它对<i>特定某一种</i>数据形态。</li>'
        '<li><b>简单模型</b>：参数少。</li></ul>'
    )
    assert convert_markdown_field(html) == expected


def test_nbsp_indentation_does_not_create_other_blocks():
    html = '&nbsp;&nbsp; # if there are no elements<br>&nbsp;&nbsp; ---------------'
    assert convert_markdown_field(html) == html


def test_unordered_list_plus_bullets():
    html = '+ First<br>+ Second'
    expected = '<ul><li>First</li><li>Second</li></ul>'
    assert convert_markdown_field(html) == expected


def test_unordered_list_dash_nbsp_indent():
    """- followed by &nbsp; entities is a list marker too (Anki stores
    repeated spaces as &nbsp;)."""
    html = '-&nbsp;&nbsp; Item'
    expected = '<ul><li>Item</li></ul>'
    assert convert_markdown_field(html) == expected


def test_unordered_list_glued_between_ol_and_ul_with_nbsp():
    """Re-conversion of a partially converted field: &nbsp;-indented bullets
    glued between </ol> and <ul>/</li> with no <br>."""
    html = (
        '<ol><li><b>Clear Semantics (语义无歧义)</b></li></ol>'
        '&nbsp;&nbsp; * XLS 的 DSLX 是一种无副作用的函数式语言。一段代码输入什么、输出什么，行为是 100% 确定的。'
        '<ul><li><b>对 AI 的意义</b>：确定输出。'
        '<ol><li><b>Robust Verification (形式化等价可判)</b></li></ol>'
        '&nbsp;&nbsp; * XLS 内置了形式化验证。'
        '</li><li><b>对 AI 的意义</b>：自动阅卷。</li></ul>'
    )
    out = convert_markdown_field(html)
    assert (
        '<ul><li>XLS 的 DSLX 是一种无副作用的函数式语言。一段代码输入什么、输出什么，行为是 100% 确定的。</li></ul>'
        in out
    )
    assert '<ul><li>XLS 内置了形式化验证。</li></ul>' in out
    assert '* XLS' not in out
    assert convert_markdown_field(out) == out


def test_unordered_list_glued_after_closing_list_followed_by_br_items():
    """Glued first bullet after </ul> merges with subsequent <br>-separated bullets."""
    html = '<ul><li>Intro</li></ul>&nbsp; - First<br>&nbsp; - Second'
    expected = '<ul><li>Intro</li></ul><ul><li>First</li><li>Second</li></ul>'
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_glued_list_split_skips_dialogue_inside_open_dd():
    """Wiktionary <dd> dialogue quotes ending at </dd></dl></li>\\n stay idempotent."""
    html = (
        '<dl><dd>- Map?<br>- But you kept the map?<br>'
        '- Oh, sure. Why not?</dd></dl></li>\n<li>Next</li>'
    )
    out = convert_markdown_field(html)
    assert convert_markdown_field(out) == out


def test_unordered_list_after_heading_inside_open_li_real_card():
    """Real card (note 1790473702100): heading + '*&nbsp;&nbsp;' trapped inside open <li>.

    Prior conversion/paste left `<h4>4. 胶微子 (Gluino)</h4>*&nbsp;&nbsp; <b>它的原型</b>...</li>`
    inside an open `<ul><li>...`. The open list must close before `<h4>4.` and
    resume as a clean `<ul>` starting with `<li><b>它的原型</b>...</li>`.
    """
    html = (
        '<h4>3. 光微子 (Photino)</h4>'
        '<ul>'
        '<li><b>它的原型</b>：光子（Photon）。</li>'
        '<li><b>奇特属性</b>：像一个极度内向的幽灵。'
        '<h4>4. 胶微子 (Gluino)</h4>'
        '*&nbsp;&nbsp; <b>它的原型</b>：胶子（Gluon）。它像超级胶水一样把夸克死死粘在一起，形成质子和中子。</li>'
        '<li><b>它的变身</b>：变成了<b>“胶微子（Gluino）”</b>。</li>'
        '<li><b>奇特属性</b>：至今依然没抓到它的影子。</li>'
        '</ul>'
    )
    expected = (
        '<h4>3. 光微子 (Photino)</h4>'
        '<ul>'
        '<li><b>它的原型</b>：光子（Photon）。</li>'
        '<li><b>奇特属性</b>：像一个极度内向的幽灵。</li>'
        '</ul>'
        '<h4>4. 胶微子 (Gluino)</h4>'
        '<ul>'
        '<li><b>它的原型</b>：胶子（Gluon）。它像超级胶水一样把夸克死死粘在一起，形成质子和中子。</li>'
        '<li><b>它的变身</b>：变成了<b>“胶微子（Gluino）”</b>。</li>'
        '<li><b>奇特属性</b>：至今依然没抓到它的影子。</li>'
        '</ul>'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_unordered_list_multiple_headings_inside_open_li():
    """Multiple headings + '*&nbsp;&nbsp;' trapped in one <ul> unwrap sequentially."""
    html = (
        '<ul>'
        '<li><b>项A</b>：说明A。<h4>4. 节二</h4>*&nbsp;&nbsp; <b>配方</b>：内容2。</li>'
        '<li><b>关系</b>：说明2。<h4>5. 节三</h4>*&nbsp;&nbsp; <b>配方</b>：内容3。</li>'
        '<li><b>意义</b>：说明3。</li>'
        '</ul>'
    )
    expected = (
        '<ul><li><b>项A</b>：说明A。</li></ul>'
        '<h4>4. 节二</h4>'
        '<ul><li><b>配方</b>：内容2。</li><li><b>关系</b>：说明2。</li></ul>'
        '<h4>5. 节三</h4>'
        '<ul><li><b>配方</b>：内容3。</li><li><b>意义</b>：说明3。</li></ul>'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_unordered_list_last_item_after_heading_inside_open_li():
    """Heading + '*&nbsp;&nbsp;' in the final <li> before </ul> closes cleanly."""
    html = (
        '<ul><li><b>前项</b>：说明。'
        '<h3>2. 例子</h3>* <b>股票投资</b>：</li></ul>'
        '&nbsp; 后续段落。'
    )
    expected = (
        '<ul><li><b>前项</b>：说明。</li></ul>'
        '<h3>2. 例子</h3>'
        '<ul><li><b>股票投资</b>：</li></ul>'
        '&nbsp; 后续段落。'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_unordered_list_unconverted_glued_to_heading_and_bullet_idempotent():
    """Unconverted list item glued to <hN>...</hN> + next bullet converts in one pass."""
    html = (
        '*&nbsp;&nbsp; <b>缺失</b>：说明。'
        '<h3>2. 优缺点</h3>*&nbsp;&nbsp; <b>优点</b>：<br>'
        '&nbsp;&nbsp;&nbsp; *&nbsp;&nbsp; <b>极速</b>：很快。'
    )
    expected = (
        '<ul><li><b>缺失</b>：说明。</li></ul>'
        '<h3>2. 优缺点</h3>'
        '<ul><li><b>优点</b>：</li><li><b>极速</b>：很快。</li></ul>'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_unordered_list_after_hr_inside_open_li():
    """Real card pattern (note 1789428165141): <hr> + '*&nbsp;&nbsp;' trapped inside open <li>."""
    html = (
        '<ul>'
        '<li><b>应用</b>：内部几乎都是AB类放大器。'
        '<hr>*&nbsp;&nbsp; <b>音质（保真度）</b>：A类 &gt; AB类 &gt; B类 &gt; C类</li>'
        '<li><b>效率（省电/不发热）</b>：C类 &gt; B类 &gt; AB类 &gt; A类</li>'
        '</ul>'
    )
    expected = (
        '<ul><li><b>应用</b>：内部几乎都是AB类放大器。</li></ul>'
        '<hr>'
        '<ul>'
        '<li><b>音质（保真度）</b>：A类 &gt; AB类 &gt; B类 &gt; C类</li>'
        '<li><b>效率（省电/不发热）</b>：C类 &gt; B类 &gt; AB类 &gt; A类</li>'
        '</ul>'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_unordered_list_last_item_after_hr_inside_open_li():
    """<hr/> + '*&nbsp;&nbsp;' in the final <li> before </ul> closes cleanly."""
    html = '<ul><li><b>前项</b>：说明。<hr/>*&nbsp;&nbsp; <b>后项</b>：内容。</li></ul>后续'
    expected = '<ul><li><b>前项</b>：说明。</li></ul><hr/><ul><li><b>后项</b>：内容。</li></ul>后续'
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_unordered_list_unconverted_glued_to_hr_and_bullet_idempotent():
    """Unconverted list item glued to <hr> + next bullet converts in one pass."""
    html = (
        '&nbsp;&nbsp;&nbsp; *&nbsp;&nbsp; 第一组末项。'
        '<hr>*&nbsp;&nbsp; <b>第一代</b>：内容。<br>'
        '*&nbsp;&nbsp; <b>第二代</b>：内容。'
    )
    expected = (
        '<ul><li>第一组末项。</li></ul>'
        '<hr>'
        '<ul><li><b>第一代</b>：内容。</li><li><b>第二代</b>：内容。</li></ul>'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_unordered_list_glued_after_hr_after_closing_list():
    """Bullet glued immediately after <hr> following a closed list converts cleanly."""
    html = (
        '<ol><li>最后一步。</li></ol>'
        '<hr>-&nbsp;&nbsp; <b>要点一</b>：说明。<br>'
        '-&nbsp;&nbsp; <b>要点二</b>：说明。'
    )
    expected = (
        '<ol><li>最后一步。</li></ol>'
        '<hr>'
        '<ul><li><b>要点一</b>：说明。</li><li><b>要点二</b>：说明。</li></ul>'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_hr_without_bullet_inside_li_unchanged():
    """<hr> inside <li> without a following glued bullet stays unchanged."""
    html = '<ul><li>前段。<hr>后段普通文本。</li></ul>'
    assert convert_markdown_field(html) == html


# ---------------------------------------------------------------------------
# Ordered lists
# ---------------------------------------------------------------------------


def test_ordered_list():
    html = '1. First<br>2. Second<br>3. Third'
    expected = '<ol><li>First</li><li>Second</li><li>Third</li></ol>'
    assert convert_markdown_field(html) == expected


# ---------------------------------------------------------------------------
# Horizontal rule
# ---------------------------------------------------------------------------


def test_horizontal_rule_dashes():
    html = '---'
    assert convert_markdown_field(html) == '<hr>'


def test_horizontal_rule_asterisks():
    html = '***'
    assert convert_markdown_field(html) == '<hr>'


# ---------------------------------------------------------------------------
# Blockquote
# ---------------------------------------------------------------------------


def test_blockquote():
    html = '> This is a quote'
    expected = '<blockquote style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; background-color: rgba(150, 150, 150, 0.08);">This is a quote</blockquote>'
    assert convert_markdown_field(html) == expected


def test_blockquote_html_encoded():
    html = '&gt; This is an encoded quote'
    expected = '<blockquote style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; background-color: rgba(150, 150, 150, 0.08);">This is an encoded quote</blockquote>'
    assert convert_markdown_field(html) == expected


def test_blockquote_multiple_br():
    html = '> Line one<br>&gt; Line two'
    expected = '<blockquote style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; background-color: rgba(150, 150, 150, 0.08);">Line one<br>Line two</blockquote>'
    assert convert_markdown_field(html) == expected


def test_blockquote_nbsp_before_marker():
    """Real pattern: Anki stores indented '> ' as leading &nbsp; entities."""
    html = '&nbsp;&nbsp;&nbsp; &gt; Indented quote'
    expected = '<blockquote style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; background-color: rgba(150, 150, 150, 0.08);">Indented quote</blockquote>'
    assert convert_markdown_field(html) == expected


def test_blockquote_nbsp_after_marker():
    """&nbsp; after '>' / '&gt;' is treated as the separator space."""
    html = '&nbsp;&nbsp;&nbsp; &gt;&nbsp;Indented quote'
    expected = '<blockquote style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; background-color: rgba(150, 150, 150, 0.08);">Indented quote</blockquote>'
    assert convert_markdown_field(html) == expected


def test_blockquote_glued_to_following_ul_real_card():
    """Real card (note 1795654604895): &nbsp;-indented '&gt;' glued to <ul>.

    A prior pass converted the surrounding lists and stripped <br> next to
    <ul>, leaving `&nbsp;&nbsp;&nbsp; &gt; <b>...</b>` glued directly onto
    `<ul><li>...</li></ul>` with no <br> separator.
    """
    html = (
        '<ul><li><b>具体问什么？</b></li></ul>'
        '&nbsp;&nbsp;&nbsp; 对于一般形式的线性规划问题（\\(n\\) 个变量）：<br>'
        '&nbsp;&nbsp;&nbsp; &gt; <b>是否存在一个强多项式时间算法，使得求解所需的算术运算和比较步数仅是维度 \\(m\\) 和 \\(n\\) 的多项式？</b>'
        '<ul><li><b>为什么这个问题难倒了数学界几十年？</b></li></ul>'
    )
    out = convert_markdown_field(html)
    bq = (
        '<blockquote style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; '
        'background-color: rgba(150, 150, 150, 0.08);">'
        '<b>是否存在一个强多项式时间算法，使得求解所需的算术运算和比较步数仅是维度 \\(m\\) 和 \\(n\\) 的多项式？</b>'
        '</blockquote>'
    )
    assert bq in out
    assert '<ul><li><b>为什么这个问题难倒了数学界几十年？</b></li></ul>' in out
    assert out.index(bq) < out.index('<ul><li><b>为什么')
    assert '&gt;' not in out
    assert convert_markdown_field(out) == out


def test_blockquote_glued_after_closing_list_and_before_ul():
    """&nbsp;-indented blockquote glued between </ul> and <ul> converts cleanly."""
    html = '<ul><li>Intro</li></ul>&nbsp;&nbsp;&nbsp; &gt; Quote text<ul><li>Next</li></ul>'
    expected = (
        '<ul><li>Intro</li></ul>'
        '<blockquote style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; '
        'background-color: rgba(150, 150, 150, 0.08);">Quote text</blockquote>'
        '<ul><li>Next</li></ul>'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_blockquote_in_leaf_div_with_nbsp():
    """Leaf <div> run containing an &nbsp;-indented blockquote line unwraps and converts."""
    html = '<div>Intro</div><div>&nbsp;&nbsp;&nbsp; &gt; Indented quote</div>'
    expected = (
        'Intro'
        '<blockquote style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; '
        'background-color: rgba(150, 150, 150, 0.08);">Indented quote</blockquote>'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_gt_comparison_not_blockquote():
    """Comparison expressions like '&gt;50%' must not become blockquotes."""
    html = '&nbsp;&nbsp;&nbsp; &gt;50% of cases<br>&gt;100'
    assert convert_markdown_field(html) == html


def test_blockquote_with_inner_unordered_list():
    """Blockquote lines containing `* ` bullets convert to <ul> inside <blockquote>."""
    html = (
        '1931 年，数学家海因茨·霍普夫发现了一个奇迹：<br>'
        '&gt; **四维空间里的那个三维球面 \\(S^3\\)**<br>'
        '&gt; * 它的**底空间**是普通的二维球面 **\\(S^2\\)**（地球仪表面）；<br>'
        '&gt; * 粘在地球仪每一个点上的**纤维**，是一个一维圆圈 **\\(S^1\\)**；<br>'
        '&gt; * 它们以一种高度对称、不可解开的方式“拧”在一起，严丝合缝地拼出了 **\\(S^3\\)**！<br>'
        '数学上把这套结构简记为：'
    )
    expected = (
        '1931 年，数学家海因茨·霍普夫发现了一个奇迹：'
        '<blockquote style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; '
        'background-color: rgba(150, 150, 150, 0.08);">'
        '<b>四维空间里的那个三维球面 \\(S^3\\)</b>'
        '<ul>'
        '<li>它的<b>底空间</b>是普通的二维球面 <b>\\(S^2\\)</b>（地球仪表面）；</li>'
        '<li>粘在地球仪每一个点上的<b>纤维</b>，是一个一维圆圈 <b>\\(S^1\\)</b>；</li>'
        '<li>它们以一种高度对称、不可解开的方式“拧”在一起，严丝合缝地拼出了 <b>\\(S^3\\)</b>！</li>'
        '</ul>'
        '</blockquote>'
        '数学上把这套结构简记为：'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_existing_blockquote_with_unconverted_list_real_card():
    """Real card (note 1796627405411): broken intermediate inside <blockquote>.

    A prior pass converted the outer `&gt; ` lines into `<blockquote ...>` while
    leaving inner `* ` bullets unconverted. Re-converting must convert the
    inner list inside the blockquote without letting `</blockquote>` or trailing
    prose bleed into `<li>`.
    """
    html = (
        '1931 年，数学家海因茨·霍普夫（Heinz Hopf）发现了一个震惊数学界的奇迹：'
        '<blockquote style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; '
        'background-color: rgba(150, 150, 150, 0.08);">'
        '<b>四维空间里的那个三维球面 \\(S^3\\)，其实是一个极度精妙的、拧在一起的“纤维丛”！</b><br>'
        '* 它的<b>底空间</b>是普通的二维球面 <b>\\(S^2\\)</b>（地球仪表面）；<br>'
        '* 粘在地球仪每一个点上的<b>纤维</b>，是一个一维圆圈 <b>\\(S^1\\)</b>；<br>'
        '* 它们以一种高度对称、不可解开的方式“拧”在一起，严丝合缝地拼出了 <b>\\(S^3\\)</b>！'
        '</blockquote>'
        '数学上把这套结构简记为：<br>\\[S^1 \\longrightarrow S^3 \\longrightarrow S^2\\]'
    )
    expected = (
        '1931 年，数学家海因茨·霍普夫（Heinz Hopf）发现了一个震惊数学界的奇迹：'
        '<blockquote style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; '
        'background-color: rgba(150, 150, 150, 0.08);">'
        '<b>四维空间里的那个三维球面 \\(S^3\\)，其实是一个极度精妙的、拧在一起的“纤维丛”！</b>'
        '<ul>'
        '<li>它的<b>底空间</b>是普通的二维球面 <b>\\(S^2\\)</b>（地球仪表面）；</li>'
        '<li>粘在地球仪每一个点上的<b>纤维</b>，是一个一维圆圈 <b>\\(S^1\\)</b>；</li>'
        '<li>它们以一种高度对称、不可解开的方式“拧”在一起，严丝合缝地拼出了 <b>\\(S^3\\)</b>！</li>'
        '</ul>'
        '</blockquote>'
        '数学上把这套结构简记为：<br>\\[S^1 \\longrightarrow S^3 \\longrightarrow S^2\\]'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out


def test_blockquote_with_nested_quote_and_code_block():
    """Nested blockquotes and fenced code blocks inside blockquotes convert cleanly."""
    html = '&gt; # Title<br>&gt; &gt; nested quote<br>&gt; ```py<br>&gt; x = 1 * 2<br>&gt; ```'
    out = convert_markdown_field(html)
    assert out.startswith('<blockquote ')
    assert '<h1>Title</h1>' in out
    assert '<blockquote ' in out[len('<blockquote ') :]
    assert '<code class="language-py">x = 1 * 2</code>' in out
    assert '<i>' not in out
    assert convert_markdown_field(out) == out


def test_multiple_existing_blockquotes_and_unclosed_blockquote():
    """Multiple inline blockquotes convert independently; unclosed tags stay intact."""
    html = '<blockquote>* a</blockquote> mid <blockquote>* b</blockquote>'
    bq_style = (
        'style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; '
        'background-color: rgba(150, 150, 150, 0.08);"'
    )
    expected = (
        f'<blockquote {bq_style}><ul><li>a</li></ul></blockquote>'
        ' mid '
        f'<blockquote {bq_style}><ul><li>b</li></ul></blockquote>'
    )
    out = convert_markdown_field(html)
    assert out == expected
    assert convert_markdown_field(out) == out

    unclosed = f'<blockquote {bq_style}>unclosed<br>plain text'
    assert convert_markdown_field(unclosed) == unclosed


# ---------------------------------------------------------------------------
# Mixed content
# ---------------------------------------------------------------------------


def test_heading_with_bold_and_code():
    """A heading line that also has bold and code."""
    html = '#### 使用 **`LDG`** 指令'
    result = convert_markdown_field(html)
    assert result.startswith('<h4>')
    assert '<b><code>LDG</code></b>' in result
    assert result.endswith('</h4>')


def test_multiline_mixed():
    """Heading, prose, list items across <br>."""
    html = '#### Heading<br>' 'Some **bold** text<br>' '<br>' '- Item one<br>' '- Item two'
    result = convert_markdown_field(html)
    assert '<h4>Heading</h4>' in result
    assert '<b>bold</b>' in result
    assert '<ul><li>Item one</li><li>Item two</li></ul>' in result


# ---------------------------------------------------------------------------
# MathJax passthrough
# ---------------------------------------------------------------------------


def test_mathjax_inline_passthrough():
    r"""Don't mangle \(...\) MathJax expressions."""
    html = r'Energy \(E = mc^2\) is important'
    assert convert_markdown_field(html) == html


def test_mathjax_block_passthrough():
    r"""Don't mangle \[...\] MathJax expressions."""
    html = r'Block: \[E = mc^2\]'
    assert convert_markdown_field(html) == html


def test_anki_mathjax_tag_passthrough():
    html = '<anki-mathjax>x^2</anki-mathjax>'
    assert convert_markdown_field(html) == html


def test_mathjax_star_passthrough():
    r"""\(*\) — a star inside MathJax is not an emphasis delimiter."""
    html = r'C*-代数中，\(*\) 表示对合'
    assert convert_markdown_field(html) == html


def test_mathjax_stars_not_paired_across_segments():
    r"""Single-star math segments on one line must not pair up as italic."""
    html = r'算子 \(a^*\) 与 \(b^*\) 满足交换律'
    assert convert_markdown_field(html) == html


def test_mathjax_double_star_not_bold():
    r"""** inside MathJax is exponent/convolution notation, not bold."""
    html = r'卷积 \(f**g\) 与伴随 \(A^{**}\)'
    assert convert_markdown_field(html) == html


def test_dollar_math_stars_not_italic():
    r"""$*$-style dollar math: stars inside $...$ are not emphasis markers."""
    html = '这是 $*$ 与 $*$ 两种记号'
    assert convert_markdown_field(html) == html


def test_dollar_currency_pairs_untouched():
    """Currency amounts are not math and pass through unchanged."""
    html = '价格是 $5 和 $10，合计 $15'
    assert convert_markdown_field(html) == html


def test_prose_between_dollars_still_converts():
    """Prose spanning two dollar amounts is not math: bold inside must
    still convert."""
    html = 'pay $5 **today** and $10 later'
    expected = 'pay $5 <b>today</b> and $10 later'
    assert convert_markdown_field(html) == expected


# ---------------------------------------------------------------------------
# Idempotency and no-op
# ---------------------------------------------------------------------------


def test_idempotent():
    """Running twice gives the same result."""
    html = '#### Heading<br>**bold** `code`<br>- item'
    first = convert_markdown_field(html)
    second = convert_markdown_field(first)
    assert first == second


def test_empty_string():
    assert convert_markdown_field('') == ''


def test_no_markdown():
    html = 'Just plain text with no markdown'
    assert convert_markdown_field(html) == html


def test_already_html_unchanged():
    """Already-converted HTML should pass through unchanged."""
    html = '<h4>Heading</h4><br><b>bold</b>'
    assert convert_markdown_field(html) == html


def test_plain_text_no_change():
    """Plain text with no markdown markers is byte-identical."""
    html = '为什么 LDG 有助于延迟隐藏？'
    assert convert_markdown_field(html) == html


# ---------------------------------------------------------------------------
# Real-world integration: the LDG card back field
# ---------------------------------------------------------------------------


def test_real_world_ldg_card():
    """Full back field from the real LDG card, verifying key conversions."""
    html = (
        '#### ① 在本地访存时，它是"更智能"的加载<br>'
        '对只读数据使用 `LDG`，意味着这部分访问不会挤占 L1 的宝贵空间。'
        'L1 可以安心地为频繁重用的临时变量（如求和结果、中间寄存器溢出）服务。'
        '**这让 GPU 的片上缓存资源分配更合理，局部性更好，从而让 Warp 切换延迟隐藏的效率更高。**<br>'
        '<br>'
        '#### ② 在远程 RDMA 访问中，它是"本地加载"的语义起点<br>'
        '在我之前的解释中，GPU 要能透明地把远程数据拉进来，核心思想就是复用本地的内存加载通路。'
        '**`LDG`（以及 `LD`）这类全局加载指令，恰好是这条通路的"触发点"**：<br>'
        '<br>'
        '- 当 warp 执行一条 `LDG [remote_addr]` 指令时，LSU（加载存储单元）会先查本地 TLB 和物理地址。<br>'
        '- 如果页表标记该地址属于远端 GPU 内存（通过 NVLink/UEC 等互联），那么这次加载就会被转成一次 RDMA 读取请求。<br>'
        '- 该 warp 会被换出，切换到其他 warp 继续计算。<br>'
        '- 等 RDMA 响应将数据直接注入 L2 缓存（甚至进一步推送到 L1/只读缓存）后，warp 被唤醒，仿佛只是经历了一次慢一点的缓存未命中。<br>'
        '<br>'
        '也就是说，**`LDG` 让"远端内存访问"在软件和指令层面看起来和本地全局加载没有任何区别**，'
        '只是延迟从几百纳秒（HBM）变成了几微秒（网络）。'
        '而 GPU 正是利用它海量 warp 的零开销切换，把这些多出来的微秒完全"吃"掉——'
        '这就是 Cache 层面隐藏 RDMA 延迟的根本。'
    )
    result = convert_markdown_field(html)

    # Headings converted
    assert '<h4>① 在本地访存时，它是"更智能"的加载</h4>' in result
    assert '<h4>② 在远程 RDMA 访问中，它是"本地加载"的语义起点</h4>' in result

    # Bold converted
    assert (
        '<b>这让 GPU 的片上缓存资源分配更合理，局部性更好，从而让 Warp 切换延迟隐藏的效率更高。</b>'
        in result
    )

    # Inline code converted
    assert '<code>LDG</code>' in result
    assert '<code>LDG [remote_addr]</code>' in result

    # List items wrapped
    assert '<ul>' in result
    assert '<li>' in result

    # No raw markdown markers left
    assert '####' not in result
    # (** may appear inside already-converted bold content check is complex,
    # just verify the key conversions happened)


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_asterisk_not_list_in_prose():
    """A * in prose (not at line start) is not a list item."""
    html = 'This is 5 * 3 = 15'
    assert convert_markdown_field(html) == html


def test_hash_not_heading_mid_line():
    """A # mid-line is not a heading."""
    html = 'Issue #42 is important'
    assert convert_markdown_field(html) == html


def test_consecutive_blank_br_preserved():
    """<br><br> (blank line) passes through."""
    html = 'Line one<br><br>Line two'
    result = convert_markdown_field(html)
    assert '<br>' in result


def test_existing_html_tags_preserved():
    """Existing <b>, <code> etc. in the field are not double-wrapped."""
    html = 'Already <b>bold</b> and <code>code</code>'
    assert convert_markdown_field(html) == html


# ---------------------------------------------------------------------------
# Code Blocks
# ---------------------------------------------------------------------------


def test_code_block_cpp():
    """Verify that a code block wraps code correctly and protects it from inner markdown formatting."""
    html = (
        '```cpp<br>'
        '__global__ void kernel(const float* __restrict__ input, float* output) {<br>'
        '&nbsp;&nbsp;&nbsp; // 使用 __ldg() 从全局内存只读加载<br>'
        '&nbsp;&nbsp;&nbsp; float val = __ldg(input + threadIdx.x);<br>'
        '&nbsp;&nbsp;&nbsp; output[threadIdx.x] = val * val;<br>'
        '}<br>'
        '```'
    )
    expected = (
        '<pre style="background-color: #1e1e1e; color: #d4d4d4; padding: 12px 16px; border-radius: 6px; overflow-x: auto; font-family: SFMono-Regular, Consolas, Liberation Mono, Menlo, monospace; font-size: 0.85em; line-height: 1.5; margin: 10px 0;"><code class="language-cpp">__global__ void kernel(const float* __restrict__ input, float* output) {<br>'
        '&nbsp;&nbsp;&nbsp; // 使用 __ldg() 从全局内存只读加载<br>'
        '&nbsp;&nbsp;&nbsp; float val = __ldg(input + threadIdx.x);<br>'
        '&nbsp;&nbsp;&nbsp; output[threadIdx.x] = val * val;<br>'
        '}</code></pre>'
    )
    assert convert_markdown_field(html) == expected


def test_code_block_protects_asterisks():
    """Make sure * in a code block is not converted to italic/bold."""
    html = '```c<br>' 'int *ptr = &val;<br>' '```'
    expected = '<pre style="background-color: #1e1e1e; color: #d4d4d4; padding: 12px 16px; border-radius: 6px; overflow-x: auto; font-family: SFMono-Regular, Consolas, Liberation Mono, Menlo, monospace; font-size: 0.85em; line-height: 1.5; margin: 10px 0;"><code class="language-c">int *ptr = &val;</code></pre>'
    assert convert_markdown_field(html) == expected


def test_code_block_fence_glued_to_closing_tag():
    """Fence glued onto preceding block HTML with no <br> before it.

    Anki's paste sometimes closes a block tag (e.g. `</ul>`) right before an
    opening ``` fence instead of inserting <br> — mirrors the real Back field
    of the 'JNZ（Jump if Not Zero，非零则跳转）' note. `_parse_code_blocks`
    requires the fence to start the part, so without splitting the fence off
    the block passes through unconverted.
    """
    html = (
        '<ul><li><b>示例</b>：</li></ul>'
        '```assembly<br>'
        '&nbsp; MOV CX, 5<br>'
        '&nbsp; JNZ LOOP_START<br>'
        '```'
    )
    out = convert_markdown_field(html)
    assert '<pre style=' in out
    assert '<code class="language-assembly">' in out
    assert '&nbsp; MOV CX, 5' in out
    assert out.startswith('<ul><li><b>示例</b>：</li></ul>')
    assert '```' not in out


def test_code_block_in_leaf_div_lines():
    """Code block when Anki stored the field as one leaf <div> per line.

    Mirrors the real 'Example: Logging Sidecar' card back field, where the
    YAML fence and every code line were wrapped in `<div>...</div>` instead
    of separated by `<br>`.
    """
    html = (
        '<div>Intro paragraph<br></div>'
        '<div><br></div>'
        '<div>```yaml</div>'
        '<div>apiVersion: v1</div>'
        '<div>kind: Pod</div>'
        '<div>metadata:</div>'
        '<div>&nbsp; name: example-pod</div>'
        '<div>```</div>'
        '<div><br></div>'
        '<div>Outro text</div>'
    )
    out = convert_markdown_field(html)
    assert '<pre style=' in out
    assert '<code class="language-yaml">' in out
    assert 'apiVersion: v1' in out
    assert 'kind: Pod' in out
    assert '&nbsp; name: example-pod' in out
    assert '```' not in out


def test_leaf_div_run_with_list_and_code():
    """A leaf-<div> run can contain both a code block and list items."""
    html = (
        '<div>```python</div>'
        '<div>def f():</div>'
        '<div>&nbsp;    pass</div>'
        '<div>```</div>'
        '<div><br></div>'
        '<div>- First item</div>'
        '<div>- Second item</div>'
    )
    out = convert_markdown_field(html)
    assert '<pre style=' in out
    assert '<code class="language-python">' in out
    assert '<ul>' in out
    assert '<li>First item</li>' in out
    assert '<li>Second item</li>' in out
    assert '```' not in out


def test_plain_leaf_div_preserved():
    """Plain prose wrapped in leaf <div>s without markdown markers is unchanged."""
    html = '<div>Just plain prose</div><div>Another line</div>'
    assert convert_markdown_field(html) == html


def test_leaf_div_code_block_idempotent():
    """Converting a leaf-<div> code block twice yields the same result."""
    html = '<div>```python</div><div>print(1)</div><div>```</div>'
    first = convert_markdown_field(html)
    second = convert_markdown_field(first)
    assert first == second


def test_code_block_fence_indented_with_nbsp():
    """Fences indented with &nbsp; entities are still recognized.

    Mirrors the real 'How to Generate a Heap Profile in a Kubernetes Pod'
    card back field, where every fenced block (including the fences
    themselves) is indented with leading `&nbsp;&nbsp; ` entities — the fence
    does not start the part, so `_parse_code_blocks` misses it.
    """
    html = (
        '1. **Import the `runtime/pprof` Package**: Ensure your application includes the necessary package.<br><br>'
        '&nbsp;&nbsp; ```go<br>'
        '&nbsp;&nbsp; import (<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; "net/http"<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; _ "net/http/pprof"<br>'
        '&nbsp;&nbsp; )<br>'
        '&nbsp;&nbsp; ```'
    )
    out = convert_markdown_field(html)
    assert '<pre style=' in out
    assert '<code class="language-go">' in out
    assert '"net/http"' in out
    assert '```' not in out


def test_code_block_fences_glued_to_lists_with_nbsp():
    """Re-conversion of a partially converted field: fences glued to <ol> tags.

    Mirrors the 'Heap Profile in a Kubernetes Pod' field after an earlier
    pass converted only the list items: the opening fence is glued onto
    `</ol>` through `&nbsp;` entities, and the closing fence is glued
    directly onto the following `<ol>`. Both must be split off — otherwise
    the fence+list part is misread as an opening fence whose "language"
    swallows the list HTML into the class attribute.
    """
    html = (
        '<ol><li><b>Step one</b>: do it.</li></ol>'
        '&nbsp;&nbsp; ```go<br>'
        '&nbsp;&nbsp; import "net/http"<br>'
        '&nbsp;&nbsp; ```'
        '<ol><li><b>Step two</b>: done.</li></ol>'
    )
    out = convert_markdown_field(html)
    assert '<code class="language-go">' in out
    assert 'import "net/http"' in out
    assert '<ol><li><b>Step two</b>: done.</li></ol>' in out
    assert 'class="language-<' not in out
    assert '```' not in out


def test_code_block_with_code_tag_wrapped_lines():
    """Code block lines wrapped in <code>...</code> are cleaned of nested <code> tags."""
    html = (
        'Intro text:<br>'
        '```<br>'
        '<code>apiVersion: v1</code><br>'
        '<code>kind: Pod</code><br>'
        '```<br>'
        'Outro text.'
    )
    out = convert_markdown_field(html)
    assert '<pre style=' in out
    assert '<code>apiVersion: v1<br>kind: Pod</code>' in out
    assert '<code><code>' not in out
    assert '```' not in out


def test_code_block_closing_fence_in_own_div():
    """Closing fence in its own nested <div>: div tags must not leak into <pre><code>.

    Mirrors the real 'sizeof in C' card back field: the code lines live in one
    nested <div> and the closing ``` fence in the next, so the last code line
    is glued to the `</div><div>` boundary. The glue split isolates the fence
    but left the structural div tags on the code line, emitting malformed
    `<pre><code>...</div><div></code></pre>` that Anki's parser then mangled.
    """
    html = (
        'sizeof是C/C++中的一个运算符。<div><br><div>例1：<br><br></div>'
        '<div>```<br>'
        'char str[20] = "0123456789";<br>'
        'int a = strlen(str); /<i>a = 10</i>/<br>'
        'int b = sizeof(str);/<i>b = 20</i>/</div>'
        '<div>```</div>'
        '<div><br>上面结果为a = 10。<br></div></div>'
    )
    out = convert_markdown_field(html)
    assert '<pre style=' in out
    assert 'char str[20] = "0123456789";' in out
    assert 'int b = sizeof(str);/<i>b = 20</i>/</code></pre>' in out
    assert '<div></code></pre>' not in out
    assert '```' not in out


def test_code_block_stray_div_tags_inside_pre_repaired():
    """Re-conversion repairs the malformed <pre> a previous buggy pass wrote.

    The buggy pass emitted `<pre ...><code>...</div><div></code></pre>` (see
    test_code_block_closing_fence_in_own_div). Users re-trigger conversion on
    exactly that stored state, so the stray structural div tags inside the
    <pre> must be stripped — literal <div> in code is stored escaped, so real
    div tags inside <pre> are never intended content.
    """
    html = (
        '<div><pre style="background-color: #1e1e1e; color: #d4d4d4; padding: 12px 16px; '
        'border-radius: 6px; overflow-x: auto; font-family: SFMono-Regular, Consolas, '
        'Liberation Mono, Menlo, monospace; font-size: 0.85em; line-height: 1.5; margin: 10px 0;">'
        '<code>char str[20] = "0123456789";<br>'
        'int b = sizeof(str);/<i>b = 20</i>/</div><div></code></pre></div>'
    )
    out = convert_markdown_field(html)
    assert '<div></code></pre>' not in out
    assert 'int b = sizeof(str);/<i>b = 20</i>/</code></pre>' in out


def test_unfenced_code_leaf_div_wrapped_as_code_block():
    """An un-fenced code paste in a single leaf <div> becomes a code block.

    Mirrors the real note 1639716063357 ('307. Range Sum Query - Mutable')
    field: LeetCode starter code pasted as one <div> with <br> line breaks
    and &nbsp; indentation, no ``` fences. Without detection the trailing
    `# ...` comment lines convert to <h1> headings.
    """
    html = (
        '<ul><li><code>NumArray(int[] nums)</code>&nbsp;Initializes.</li></ul>'
        '<div>class NumArray(object):<br><br>'
        '&nbsp;&nbsp;&nbsp; def __init__(self, nums):<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; """<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; :type nums: List[int]<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; """<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; <br><br>'
        '&nbsp;&nbsp;&nbsp; def update(self, index, val):<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; """<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; :rtype: None<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; """<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<br>'
        '# Your NumArray object will be instantiated and called as such:<br>'
        '# obj = NumArray(nums)<br>'
        '# obj.update(index,val)<br>'
        '# param_2 = obj.sumRange(left,right)<br>'
        '</div>'
    )
    out = convert_markdown_field(html)
    assert '<pre style=' in out
    assert '<code>' in out
    assert 'class NumArray(object):' in out
    assert '# obj = NumArray(nums)' in out
    assert '<h1>' not in out
    assert out.startswith('<ul><li><code>NumArray(int[] nums)</code>')


def test_unfenced_code_leaf_div_idempotent():
    """Converting a detected un-fenced code <div> twice yields the same result."""
    html = (
        '<div>class Foo(object):<br>'
        '&nbsp;&nbsp;&nbsp; def bar(self):<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; """docstring"""<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; pass<br>'
        '# construct it<br>'
        '# foo = Foo()<br>'
        '</div>'
    )
    first = convert_markdown_field(html)
    assert '<pre style=' in first
    assert convert_markdown_field(first) == first


def test_pre_block_with_hash_comment_lines_idempotent():
    """A code block whose lines start with '#' survives a second pass.

    The produced <pre> keeps <br> line breaks inside, so a repeat conversion
    splits it back into parts — without a pass-through the '#' comment lines
    would convert to <h1> headings inside the <pre>.
    """
    html = '```python<br>' 'class A:<br>' '# a comment<br>' 'x = 1<br>' '```'
    first = convert_markdown_field(html)
    assert convert_markdown_field(first) == first


def test_prose_leaf_div_with_hash_heading_not_treated_as_code():
    """A prose <div> with a real '# heading' line is still a heading, not code."""
    html = '<div># Real heading<br>Just prose here, no indentation.</div>'
    out = convert_markdown_field(html)
    assert '<h1>Real heading</h1>' in out
    assert '<pre' not in out


def test_code_like_div_inside_pre_not_wrapped():
    """A code-looking <div> nested inside a <pre> is pre content, not a paste.

    Mirrors the real note 1620417286877 field 3: an old-style <pre><code>
    block holds prose spans, an image, and a code <div>. Wrapping that div
    in fences would inject literal ``` into the <pre>.
    """
    html = (
        '<pre><code><img src="a.png"><br>'
        '<span style="color: rgb(66, 66, 66);">Some prose.</span><br>'
        '<div>class Solution:<br>'
        '&nbsp;&nbsp;&nbsp; def buildTree(self, preorder):<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; # base case<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; if left &gt; right: return None<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; root = TreeNode(preorder[0])<br>'
        '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; return root<br>'
        '</div></code></pre>'
    )
    out = convert_markdown_field(html)
    assert '```' not in out
    assert convert_markdown_field(out) == out


def test_existing_pre_span_spacing_stable_across_passes():
    """Spacing around an existing <pre> span must not drift per conversion.

    Mirrors the real note 1649567940098 field 1: prose followed by
    `<div><br><div>例1：<br><br></div><div><pre ...>`. Joining the pre span
    as a block part made _clean_spacings trim one more adjacent <br> on
    every pass.
    """
    html = (
        'sizeofを説明する prose。<div><br><div>例1：<br><br></div>'
        '<div><pre style="background-color: #1e1e1e; color: #d4d4d4; padding: 12px 16px; '
        'border-radius: 6px; overflow-x: auto; font-family: SFMono-Regular, Consolas, '
        'Liberation Mono, Menlo, monospace; font-size: 0.85em; line-height: 1.5; margin: 10px 0;">'
        '<code>int a = 1;<br>int b = 2;</code></pre></div>'
    )
    first = convert_markdown_field(html)
    assert first == html
    assert convert_markdown_field(first) == first


def test_existing_pre_span_trailing_prose_preserved():
    """Prose glued after </pre> in the same part keeps its surrounding <br>s."""
    html = (
        '<pre style="background-color: #1e1e1e; color: #d4d4d4; padding: 12px 16px; '
        'border-radius: 6px; overflow-x: auto; font-family: SFMono-Regular, Consolas, '
        'Liberation Mono, Menlo, monospace; font-size: 0.85em; line-height: 1.5; margin: 10px 0;">'
        '<code>val x = 1;<br>val y = 2;</code></pre>对比 MapReduce：<br><br>'
        '<b>不需固化</b>：说明文字'
    )
    first = convert_markdown_field(html)
    assert '对比 MapReduce：<br><br>' in first
    assert convert_markdown_field(first) == first


# ---------------------------------------------------------------------------
# Markdown Tables
# ---------------------------------------------------------------------------


def test_simple_table():
    """Verify simple table parsing."""
    html = '| col1 | col2 |<br>' '|---|---|<br>' '| val1 | val2 |'
    expected = (
        '<table style="border-collapse: collapse;">'
        '<thead><tr>'
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; ">col1</th>'
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; ">col2</th>'
        '</tr></thead>'
        '<tbody><tr>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; ">val1</td>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; ">val2</td>'
        '</tr></tbody>'
        '</table>'
    )
    assert convert_markdown_field(html) == expected


def test_table_with_alignment_and_formatting():
    """Verify table parsing with alignment (left, center, right) and formatting inside cells."""
    html = (
        '| Feature | **Lanczos** | Bicubic |<br>'
        '|:---|:---:|---:|<br>'
        '| Sharpness | `Very High` | Medium |'
    )
    expected = (
        '<table style="border-collapse: collapse;">'
        '<thead><tr>'
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; text-align: left;">Feature</th>'
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; text-align: center;"><b>Lanczos</b></th>'
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; text-align: right;">Bicubic</th>'
        '</tr></thead>'
        '<tbody><tr>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; text-align: left;">Sharpness</td>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; text-align: center;"><code>Very High</code></td>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; text-align: right;">Medium</td>'
        '</tr></tbody>'
        '</table>'
    )
    assert convert_markdown_field(html) == expected


def test_real_world_d2d_table():
    """Verify conversion of the table from the D2D card."""
    html = (
        '| 模式 | 物理介质 | 距离 | 关键特性 |<br>'
        '| :--- | :--- | :--- | :--- |<br>'
        '| **标准封装（Standard）** | 有机基板 | 约 25mm | 类似极短距的串行接口，常用于连接基于不同工艺或来自不同厂商的 Chiplet。 |<br>'
        '| **先进封装（Advanced）** | 硅中介层、桥接 | &lt; 2mm | **超高密度布线**（线宽/间距可达微米级），带宽密度极高，常用于 CPU、GPU 和 HBM 之间的紧耦合。 |'
    )
    expected = (
        '<table style="border-collapse: collapse;">'
        '<thead><tr>'
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; text-align: left;">模式</th>'
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; text-align: left;">物理介质</th>'
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; text-align: left;">距离</th>'
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; text-align: left;">关键特性</th>'
        '</tr></thead>'
        '<tbody>'
        '<tr>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; text-align: left;"><b>标准封装（Standard）</b></td>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; text-align: left;">有机基板</td>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; text-align: left;">约 25mm</td>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; text-align: left;">类似极短距的串行接口，常用于连接基于不同工艺或来自不同厂商的 Chiplet。</td>'
        '</tr>'
        '<tr>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; text-align: left;"><b>先进封装（Advanced）</b></td>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; text-align: left;">硅中介层、桥接</td>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; text-align: left;">&lt; 2mm</td>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; text-align: left;"><b>超高密度布线</b>（线宽/间距可达微米级），带宽密度极高，常用于 CPU、GPU 和 HBM 之间的紧耦合。</td>'
        '</tr>'
        '</tbody>'
        '</table>'
    )
    assert convert_markdown_field(html) == expected


def test_table_glued_to_preceding_list_no_br():
    """A table pasted right after a list: Anki opens a new <div> instead of
    inserting <br> before the header row, so the row's '|' starts partway
    through a text part rather than at its front. The table must still be
    recognized (see the UALink card investigation)."""
    html = (
        "<div><ul><li>\n<div>intro text</div></li></ul>"
        "<div>| col1 | col2 |<br>"
        "| --- | --- |<br>"
        "| a | b |<br></div></div>"
    )
    expected = (
        "<div><ul><li>\n<div>intro text</div></li></ul>"
        "<div>"
        '<table style="border-collapse: collapse;">'
        "<thead><tr>"
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; ">col1</th>'
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; ">col2</th>'
        "</tr></thead>"
        "<tbody><tr>"
        '<td style="border: 1px solid #ccc; padding: 6px 10px; ">a</td>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; ">b</td>'
        "</tr></tbody>"
        "</table>"
        "</div></div>"
    )
    assert convert_markdown_field(html) == expected


# ---------------------------------------------------------------------------
# Redundant Line Breaks Spacing
# ---------------------------------------------------------------------------


def test_no_redundant_br_after_heading():
    """Verify that a <br> immediately after a heading is removed since heading is block-level."""
    html = '#### Heading<br>Text'
    expected = '<h4>Heading</h4>Text'
    assert convert_markdown_field(html) == expected


def test_one_br_preserved_for_empty_line_after_heading():
    """Verify that if two <br>s exist (standard paragraph gap), they are removed next to block elements."""
    html = '#### Heading<br><br>Text'
    expected = '<h4>Heading</h4>Text'
    assert convert_markdown_field(html) == expected


def test_br_preserved_for_extra_empty_lines_after_heading():
    """Verify that if three <br>s exist, one extra <br> is kept to render an extra empty line."""
    html = '#### Heading<br><br><br>Text'
    expected = '<h4>Heading</h4><br>Text'
    assert convert_markdown_field(html) == expected


def test_no_redundant_br_before_heading():
    """Verify that a <br> immediately before a heading is removed."""
    html = 'Text<br>#### Heading'
    expected = 'Text<h4>Heading</h4>'
    assert convert_markdown_field(html) == expected


def test_no_redundant_br_around_table():
    """Verify that adjacent <br>s around a table are removed."""
    html = 'Text<br>| col |<br>|---|<br>| val |<br>More text'
    expected = 'Text<table style="border-collapse: collapse;"><thead><tr><th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; ">col</th></tr></thead><tbody><tr><td style="border: 1px solid #ccc; padding: 6px 10px; ">val</td></tr></tbody></table>More text'
    assert convert_markdown_field(html) == expected


def test_no_redundant_br_around_code_block():
    """Verify that adjacent <br>s around a code block are removed."""
    html = 'Text<br>' '```cpp<br>' 'void f();<br>' '```<br>' 'More text'
    expected = 'Text<pre style="background-color: #1e1e1e; color: #d4d4d4; padding: 12px 16px; border-radius: 6px; overflow-x: auto; font-family: SFMono-Regular, Consolas, Liberation Mono, Menlo, monospace; font-size: 0.85em; line-height: 1.5; margin: 10px 0;"><code class="language-cpp">void f();</code></pre>More text'
    assert convert_markdown_field(html) == expected


def test_real_world_spacing_list_to_paragraph():
    """Verify that redundant spacing between list and normal paragraph is removed."""
    html = (
        '- 远端 GPU 收到 RDMA Read 请求，从其 HBM 读出数据并封装成 RDMA 响应，发回本地。<br>'
        '- 本地网卡收到响应后，不通过传统 DMA 写入显存的某个缓冲区，而是通过**缓存一致性互联**（如 NVLink-C2C、CXL 或 PCIe/CXL 的缓存注入机制）直接**写入 L2 Cache 中对应的 Cache Line**。<br>'
        '- 如果是多个合并的请求，网卡或 L2 控制器会将大 Message 拆分成独立的 Cache Line，逐一填入 L2 的对应 set/way，并更新一致性状态（通常为 Shared 或 Exclusive）。<br><br>'
        '这一步是“Cache 层面隐藏”的关键硬件支撑——数据就绪时，它已经躺在 SM 最快能拿到的 L2 里了（甚至有可能进一步推送到 L1）。'
    )
    expected = (
        '<ul>'
        '<li>远端 GPU 收到 RDMA Read 请求，从其 HBM 读出数据并封装成 RDMA 响应，发回本地。</li>'
        '<li>本地网卡收到响应后，不通过传统 DMA 写入显存的某个缓冲区，而是通过<b>缓存一致性互联</b>（如 NVLink-C2C、CXL 或 PCIe/CXL 的缓存注入机制）直接<b>写入 L2 Cache 中对应的 Cache Line</b>。</li>'
        '<li>如果是多个合并的请求，网卡或 L2 控制器会将大 Message 拆分成独立的 Cache Line，逐一填入 L2 的对应 set/way，并更新一致性状态（通常为 Shared 或 Exclusive）。</li>'
        '</ul>'
        '这一步是“Cache 层面隐藏”的关键硬件支撑——数据就绪时，它已经躺在 SM 最快能拿到的 L2 里了（甚至有可能进一步推送到 L1）。'
    )
    assert convert_markdown_field(html) == expected


def test_mathjax_with_other_markdown():
    """Verify that text around MathJax is still formatted correctly."""
    html = 'This is **bold** with \\(x^2\\) math and `code`.'
    expected = 'This is <b>bold</b> with \\(x^2\\) math and <code>code</code>.'
    assert convert_markdown_field(html) == expected


def test_real_world_sae_card():
    """Verify formatting on the real-world SAE card line containing both HTML tags, bold, and MathJax."""
    html = '<ul><li>**编码器**：将激活向量&nbsp;\\(\\mathbf{h} \\in \\mathbb{R}^d\\)&nbsp;映射到一个更高维。</li></ul>'
    expected = '<ul><li><b>编码器</b>：将激活向量&nbsp;\\(\\mathbf{h} \\in \\mathbb{R}^d\\)&nbsp;映射到一个更高维。</li></ul>'
    assert convert_markdown_field(html) == expected


def test_bold_mixed_with_existing_html_bold():
    """Verify that **bold** is converted even if <b>already bold</b> exists on the same line."""
    html = 'This is **bold** and <b>already bold</b>.'
    expected = 'This is <b>bold</b> and <b>already bold</b>.'
    assert convert_markdown_field(html) == expected


def test_real_world_sae_card_full_line():
    """Verify formatting on the full second line of the SAE card (contains list, MathJax, and b tags)."""
    html = (
        '<ul><li>**编码器**：将激活向量&nbsp;\\(\\mathbf{h} \\in \\mathbb{R}^d\\)&nbsp;映射到一个更高维。</li>'
        '<li>**解码器**：用这组潜在特征重建原始激活。</li></ul>'
        '训练完成后，解码器权重矩阵代表一个<b>特征方向</b>。'
    )
    expected = (
        '<ul><li><b>编码器</b>：将激活向量&nbsp;\\(\\mathbf{h} \\in \\mathbb{R}^d\\)&nbsp;映射到一个更高维。</li>'
        '<li><b>解码器</b>：用这组潜在特征重建原始激活。</li></ul>'
        '训练完成后，解码器权重矩阵代表一个<b>特征方向</b>。'
    )
    assert convert_markdown_field(html) == expected


def test_upgrade_existing_tables():
    """Verify that old unstyled HTML tables are upgraded to include borders, padding, and alignments."""
    html = (
        '<table>'
        '<thead><tr><th style="text-align: center;">col1</th><th>col2</th></tr></thead>'
        '<tbody><tr><td style="text-align: right;">val1</td><td>val2</td></tr></tbody>'
        '</table>'
    )
    expected = (
        '<table style="border-collapse: collapse;">'
        '<thead><tr>'
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; text-align: center;">col1</th>'
        '<th style="border: 1px solid #ccc; padding: 6px 10px; background-color: rgba(150, 150, 150, 0.1); font-weight: bold; ">col2</th>'
        '</tr></thead>'
        '<tbody><tr>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; text-align: right;">val1</td>'
        '<td style="border: 1px solid #ccc; padding: 6px 10px; ">val2</td>'
        '</tr></tbody>'
        '</table>'
    )
    assert convert_markdown_field(html) == expected


def test_upgrade_existing_code_blocks():
    """Verify that old unstyled HTML pre/code elements are upgraded to the new dark-styled layout."""
    html = (
        'Some intro text<br>'
        '<pre><code class="language-cpp">__global__ void kernel() {}</code></pre>'
        '<br>Some outro text'
    )
    expected = (
        'Some intro text<br>'
        '<pre style="background-color: #1e1e1e; color: #d4d4d4; padding: 12px 16px; border-radius: 6px; overflow-x: auto; font-family: SFMono-Regular, Consolas, Liberation Mono, Menlo, monospace; font-size: 0.85em; line-height: 1.5; margin: 10px 0;"><code class="language-cpp">__global__ void kernel() {}</code></pre>'
        '<br>Some outro text'
    )
    assert convert_markdown_field(html) == expected


def test_upgrade_existing_blockquotes():
    """Verify that old unstyled HTML blockquote elements are upgraded to the new styled layout."""
    html = 'Intro text<br>' '<blockquote>This is an old quote</blockquote>' '<br>Outro text'
    expected = (
        'Intro text<br>'
        '<blockquote style="border-left: 4px solid #ccc; padding: 6px 12px; margin: 10px 0; background-color: rgba(150, 150, 150, 0.08);">This is an old quote</blockquote>'
        '<br>Outro text'
    )
    assert convert_markdown_field(html) == expected


# ---------------------------------------------------------------------------


# Integration: button handler
# ---------------------------------------------------------------------------


def test_on_auto_markdown_calls_save_first():
    """Button handler must saveNow before reading fields."""
    import sys
    from unittest.mock import MagicMock

    sys.modules['aqt'] = MagicMock()
    sys.modules['aqt.editor'] = MagicMock()
    sys.modules['aqt.gui_hooks'] = MagicMock()
    sys.modules['aqt.utils'] = MagicMock()

    import importlib

    import auto_markdown

    importlib.reload(auto_markdown)
    from auto_markdown import on_auto_markdown

    editor = MagicMock()
    on_auto_markdown(editor)
    editor.saveNow.assert_called_once()


def test_apply_converts_all_fields():
    """_apply_markdown processes every field, not just Front/Back."""
    import sys
    from unittest.mock import MagicMock

    sys.modules['aqt'] = MagicMock()
    sys.modules['aqt.editor'] = MagicMock()
    sys.modules['aqt.gui_hooks'] = MagicMock()
    sys.modules['aqt.utils'] = MagicMock()

    import importlib

    import auto_markdown

    importlib.reload(auto_markdown)
    from auto_markdown import _apply_markdown

    editor = MagicMock()
    editor.note.keys.return_value = ['Front', 'Back', 'Text', 'Extra']
    editor.note.fields = [
        '#### Front heading',
        '#### Back heading',
        '#### Text heading',
        '#### Extra heading',
    ]
    editor.addMode = False

    _apply_markdown(editor)

    assert editor.note.fields[0] == '<h4>Front heading</h4>'
    assert editor.note.fields[1] == '<h4>Back heading</h4>'
    assert editor.note.fields[2] == '<h4>Text heading</h4>'
    assert editor.note.fields[3] == '<h4>Extra heading</h4>'
    editor.note.flush.assert_called_once()
    editor.loadNoteKeepingFocus.assert_called_once()


def test_shortcut_registration():
    """on_editor_did_init_shortcuts appends Ctrl+M to the shortcuts list."""
    import sys
    from unittest.mock import MagicMock

    sys.modules['aqt'] = MagicMock()
    sys.modules['aqt.editor'] = MagicMock()
    sys.modules['aqt.gui_hooks'] = MagicMock()
    sys.modules['aqt.utils'] = MagicMock()

    import importlib

    import auto_markdown

    importlib.reload(auto_markdown)
    from auto_markdown import on_editor_did_init_shortcuts

    shortcuts = []
    editor = MagicMock()
    on_editor_did_init_shortcuts(shortcuts, editor)

    assert len(shortcuts) == 1
    assert shortcuts[0][0] == "Ctrl+M"
    assert callable(shortcuts[0][1])
