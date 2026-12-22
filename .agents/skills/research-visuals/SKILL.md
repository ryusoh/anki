---
name: research-visuals
description: Turn verified numbers or structures from a research doc into IEEE-standard inline HTML/SVG PNG/PDF figures via the shared ~/dev/fund renderer (zero new repo dependencies).
---

# Research Visuals Skill (/research-visuals)

Create crisp, publication-grade static visuals (`{{args}}`) following **IEEE
Author Center figure standards by default**, built from **already verified**
evidence with inline HTML/SVG and rendered via the shared local renderer in
`~/dev/fund` (zero new dependencies, zero API keys, zero external URLs or CDNs).

## Placement & hygiene

- **Point-in-time research docs (`docs/`):** Write final PNGs to
  `docs/research/visuals/<slug>.png` (or `docs/visuals/<slug>.png` for timeless
  subsystem diagrams) and embed with a relative path
  (`![Fig. 1 short alt](<visuals/slug.png>)` — drop angle brackets in real docs)
  plus an italic caption (`*Fig. 1. ... Sources: ...*`) immediately below.
- **Living docs:** Embed only timeless structural diagrams; prefer Mermaid for
  simple editable flows. Never bake fast-changing metrics into PNGs in living
  docs.
- **No committed intermediates:** Keep all HTML sources and drafts under the
  session scratchpad or gitignored `scratch/research-visuals/`. Only final
  audited PNGs belong under `docs/**/visuals/`.

## Format routing & IEEE defaults

- **Tables and spec matrices:** Native Markdown tables — never a PNG.
- **Simple flows / state graphs:** Mermaid blocks (diffable in git).
- **Charts, waterfalls, comparisons, and exact diagrams:** Inline HTML + SVG:
  - **Column width:** Exact `3.5in` (single column) or `7.16in` (double column).
  - **Resolution:** `300 DPI` for color/grayscale PNG; `600 DPI` for pure B&W
    line art; `.pdf` output for embedded-font vector PDF.
  - **Typography (1:1 `viewBox`):** `Helvetica, Arial, sans-serif`, `8–10 pt`
    (`6 pt` hard floor), `font-variant-numeric: tabular-nums`.
  - **Units & axes:** Parentheses `( )` (never `[ ]`), pure `#FFFFFF` ground,
    boxed `0.75 pt` black axes, short inward ticks, `>= 40 px` right margin for
    outside bar labels.
  - **Grayscale/CVD safety:** Never color alone — pair high-contrast fills with
    SVG `<pattern>` diagonal hatching, dash styles, or distinct markers. Reserve
    hatching strictly for semantically distinct series matching the legend.
  - **Captions:** Omit `<h1>` inside the graphic; center `(a)` / `(b)` below
    panels and put `*Fig. 1. ... Sources: ...*` in Markdown below the image.

## Render workflow (shared renderer in `~/dev/fund`)

Write the HTML to `scratch/research-visuals/<slug>.html` with `html, body` sized
in `in` and `min-height: 0` on flex/grid containers holding `<svg>`. Render via:

```sh
node ~/dev/fund/scripts/render_research_visual.mjs scratch/research-visuals/<slug>.html docs/research/visuals/<slug>.png --dpi 300
```

Pass `--dpi 600` for pure B&W line art, `--width-in 3.5` for single-column IEEE
figures, or a `.pdf` output path for vector PDF. The script fails on viewport
overflow and prints exact pixels, KB, and effective DPI.

## Mandatory visual audit

1. Open every rendered PNG and verify no clipped legends, `(a)`/`(b)` labels,
   bars, or annotations; grayscale readability; exact spelling, `()` units, and
   verbatim match against the doc.
2. Fix once in scratch and re-render if defective; otherwise fall back to a
   native Markdown table or Mermaid block.
3. Run `make docs-check` (and `make fmt` when finalizing).
