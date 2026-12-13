# Anki's MathJax rendering: the real engine, and how to reproduce it

A card field is typeset by **two different MathJax setups** inside Anki. A
formula that the editor preview shows correctly can still render wrong in the
reviewer. For rendering bugs, reproduce against the reviewer's engine and
config — not mathjax.org defaults, and not the editor.

Verified on Anki 25.02.5 (macOS, Qt6 webview). Source links are pinned to the
[`25.02.5` tag](https://github.com/ankitects/anki/tree/25.02.5).

## Reviewer, Preview dialog, and browser preview

The reviewer and `qt/aqt/browser/previewer.py` load `js/mathjax.js` and
`js/vendor/mathjax/tex-chtml-full.js` (CHTML output). The config is
[`ts/mathjax/index.ts`](https://github.com/ankitects/anki/blob/25.02.5/ts/mathjax/index.ts):

```ts
tex: {
    displayMath: [["\\[", "\\]"]],
    processEscapes: false,
    processEnvironments: false,
    processRefs: false,
    packages: {
        "[+]": ["noerrors", "mathtools"],
        "[-]": ["textmacros"], // text-mode content is NOT macro-processed
    },
}
```

The bundle is MathJax 3.x (`package.json`: `"mathjax": "^3.1.2"`); the behaviour
below was checked against `mathjax-full@3.2.2`.

## The editor preview uses a different build

[`ts/editable/mathjax.ts`](https://github.com/ankitects/anki/blob/25.02.5/ts/editable/mathjax.ts)
imports `mathjax/es5/tex-svg-full` and renders each `<anki-mathjax>` to an SVG
`data:` URI. That build **keeps `textmacros`**, so `\text{C4\_mine}` looks
correct in the editor while the reviewer prints the backslash. Do not treat the
editor preview as authoritative for rendering bugs.

## What removing `textmacros` changes

Text-mode groups (`\text`, `\textbf`, `\textit`, `\texttt`, `\textsf`,
`\textnormal`, `\mbox`) exist, but their contents are emitted verbatim:
backslash escapes and macros inside them are literal text.

| Formula                  | Vanilla MathJax 3 (textmacros on) | Anki reviewer (off)         |
| ------------------------ | --------------------------------- | --------------------------- |
| `\text{C4\_mine}`        | `C4_mine`                         | **`C4\_mine`** (backslash!) |
| `\text{C4_mine}`         | error (`_` in text mode)          | `C4_mine`                   |
| `\text{C4}\_\text{mine}` | `C4_mine`                         | `C4_mine`                   |

The same class covers `\%`, `\&`, and macros such as `\alpha` inside a text
group. Write escapes in math mode instead: split `\text{A\_B}` into
`\text{A}\_\text{B}`, which renders the same with and without `textmacros`.

`auto_mathjax` performs that split in `_fix_text_mode_underscores`
(`auto_mathjax/__init__.py`); the regression test is
`test_text_mode_underscore_is_split` in `auto_mathjax/tests/test_convert.py`
(note 1797179572367).

## Reproduce the reviewer's render offline

Install MathJax once (outside the repo):

```sh
mkdir -p /tmp/mjcheck && cd /tmp/mjcheck
npm init -y >/dev/null && npm i mathjax-full@3.2.2 --no-audit --no-fund
```

```js
const { mathjax } = require("mathjax-full/js/mathjax.js");
const { TeX } = require("mathjax-full/js/input/tex.js");
const { CHTML } = require("mathjax-full/js/output/chtml.js");
const { liteAdaptor } = require("mathjax-full/js/adaptors/liteAdaptor.js");
const { RegisterHTMLHandler } = require("mathjax-full/js/handlers/html.js");
const { AllPackages } = require("mathjax-full/js/input/tex/AllPackages.js");

const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);
const packages = AllPackages.filter((p) => p !== "textmacros"); // Anki's config
const html = `<ul><li>\\(v_{\\text{C4\\_mine}}\\)</li></ul>`; // or read a dump file

const doc = mathjax.document(`<html><body>${html}</body></html>`, {
  InputJax: new TeX({ inlineMath: [["\\(", "\\)"]], packages }),
  OutputJax: new CHTML({ fontURL: "" }), // keep it offline
});
doc.render();

const out = adaptor.outerHTML(adaptor.body(doc.document));
console.log(/mjx-merror/.test(out) ? "MERROR" : "ok");
// CHTML glyphs: class="mjx-cXX"; SVG glyphs: data-c="XX" (decoded as code points)
```

Notes:

- Render the **whole field**, not one formula at a time, when checking HTML
  context (lists, `&nbsp;`, entities).
- `adaptor.outerHTML(doc.document)` throws; serialize `adaptor.body(...)`.
- Remove `textmacros` to match Anki. Rendering the same formula **with** it is a
  useful control: if both look right, the input is portable.

## Getting the real field bytes: dump vs live collection

`tools/dump_field.py` reads a snapshot of the **on-disk** collection, so a
just-added or just-edited note can be missing until Anki flushes. When it finds
nothing, use AnkiConnect against the running app:

- `guiCurrentCard` returns the open card's raw fields — but its `cardId` is
  **not** a note id.
- Map it with `cardsInfo` (`result[0].note`), then `notesInfo` for the fields.
- `notesInfo` on a card id silently returns `[{}]`, not an error.

The bundled `debug-mathjax` skill has the repair flow for rewritten fields.
