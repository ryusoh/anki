---
version: alpha
name: Anki Dashboard & Add-ons
description: Dark-only liquid-glass Anki web dashboard (landing, 3D knowledge graph, stats terminal) paired with light/nightMode-aware Anki Qt WebView add-ons.
colors:
  primary: "#f0b90b"
  secondary: "#49a8ec"
  tertiary: "#48c78e"
  error: "#ea4335"
  neutral: "#8b949e"
  surface: "#05070d"
  on-surface: "#c9d1d9"
  surface-canvas: "#000000"
  graph-accent: "#00ff88"
  label-primary: "rgba(255, 255, 255, 0.85)"
  label-secondary: "rgba(235, 235, 245, 0.6)"
  webview-dark: "#2d2d2d"
  webview-light: "#ffffff"
  heatmap-btn-dark: "#c9d3da"
typography:
  headline-md:
    fontFamily: "JetBrains Mono"
    fontSize: 16px
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: 1px
  graph-heading:
    fontFamily: "-apple-system"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 1.3
  body-md:
    fontFamily: "JetBrains Mono"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 1.6
  body-sm:
    fontFamily: "JetBrains Mono"
    fontSize: 11px
    fontWeight: 400
    lineHeight: 1.4
  label-md:
    fontFamily: "JetBrains Mono"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 1
    letterSpacing: 0.5px
  label-sm:
    fontFamily: "JetBrains Mono"
    fontSize: 12px
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: 0.08em
spacing:
  xs: 4px
  sm: 8px
  md: 16px
  lg: 24px
  pane-padding: 16px
  card-padding-x: 24px
  card-padding-y: 22px
  graph-info-padding: 25px
  dock-padding: 3px
  table-cell-x: 16px
  table-cell-y: 7px
  terminal-cell-x: 6px
  terminal-cell-y: 4px
  breakpoint-mobile: 768px
  breakpoint-desktop-table: 1024px
  container-max-width: 900px
  timeline-max-width: 800px
rounded:
  xs: 4px
  sm: 6px
  md: 8px
  lg: 14px
  xl: 16px
  2xl: 18px
  full: 9999px
components:
  terminal-pane:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.on-surface}"
    typography: "{typography.body-md}"
    rounded: "{rounded.xl}"
    padding: "{spacing.pane-padding}"
  chart-card:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.on-surface}"
    typography: "{typography.body-md}"
    rounded: "{rounded.2xl}"
    padding: "{spacing.card-padding-y}"
  graph-timeline:
    backgroundColor: "{colors.surface-canvas}"
    textColor: "{colors.neutral}"
    typography: "{typography.label-md}"
    rounded: "{rounded.xl}"
    padding: "{spacing.pane-padding}"
  graph-info-panel:
    backgroundColor: "{colors.surface-canvas}"
    textColor: "{colors.graph-accent}"
    typography: "{typography.graph-heading}"
    rounded: "{rounded.xl}"
    padding: "{spacing.graph-info-padding}"
  nav-dock:
    backgroundColor: "{colors.surface-canvas}"
    textColor: "{colors.label-primary}"
    typography: "{typography.body-md}"
    rounded: "{rounded.sm}"
    padding: "{spacing.dock-padding}"
  table-header:
    backgroundColor: "{colors.surface-canvas}"
    textColor: "{colors.label-secondary}"
    typography: "{typography.label-sm}"
  webview-heatmap-control-dark:
    backgroundColor: "{colors.webview-dark}"
    textColor: "{colors.heatmap-btn-dark}"
    typography: "{typography.body-md}"
    rounded: "{rounded.full}"
  webview-surface-light:
    backgroundColor: "{colors.webview-light}"
    textColor: "{colors.webview-dark}"
    typography: "{typography.body-md}"
    rounded: "{rounded.sm}"
---

# Anki Dashboard & Add-ons Design System

## Overview

This repository houses two distinct visual surfaces that must stay clearly separated:

1. **Static Web Dashboard (dark-only, no build step):** Three GitHub Pages views served via ES modules and an import map — `/` (ambient landing), `/graph/` (Three.js 3D Anki Knowledge Graph with timeline scrubber), and `/terminal/` (interactive `lz@anki:~$` review/due/retention terminal with liquid-glass chart and table panes).
2. **Anki Qt WebView Add-ons (light & `nightMode` aware):** Desktop add-ons injected directly into Anki's Qt WebView (`animated_glass_background`, `review_heatmap`, `custom_background`, `enhance_main_window`, `unify_review_count_colors`, `stats_page_customizer`). Unlike the dark-only web dashboard, add-on CSS must respect Anki's native CSS variables and `.nightMode` / `.night_mode` theme classes.

## Colors

### Web Dashboard (`/`, `/graph/`, `/terminal/`)

Semantic terminal tokens originate in `css/terminal/base.css` and are mirrored in `js/commands/due.js`, `js/commands/reviews.js`, `js/commands/retention.js`, `js/config.js`, and `js/graph/graph.js`. Keep CSS and Canvas/WebGL values synchronized.

- **Primary (`#f0b90b`, `--primary-color`):** Gold accent for active titles (`.table-title`), focus rings on interactive legends/headers, and Chart.js `learn` / `retention` series (`rgba(240, 185, 11, 0.85)`–`0.9`; hover wash `--hover-bg: rgba(240, 185, 11, 0.15)`).
- **Secondary (`#49a8ec`, `--blue-color: #64b5f6`):** Cool blue for Chart.js `young` / `reviews` series (`rgba(73, 168, 236, 0.7)`–`0.85`) and ambient glass glow (`rgba(118, 183, 229, 1)` in `js/config.js`).
- **Tertiary (`#48c78e`, `--green-color: #34a853`):** Emerald green for Chart.js `mature` card series (`rgba(72, 199, 142, 0.85)`) and the terminal prompt user prefix (`.prompt-user`).
- **Error (`#ea4335`, `--red-color`):** Crimson for Chart.js `relearn` series (`rgba(234, 67, 53, 0.85)`) and destructive/error indicators (graph load error uses `#f5576c`).
- **Neutral (`#8b949e`, `--muted-text`):** Muted slate for metadata, legends, and sort/filter indicators. Chart axes use `#a9b4d0` with `rgba(255, 255, 255, 0.1)` gridlines and `rgba(2, 6, 20, 0.9)` tooltips; `/graph/` timeline metadata and spinner accent use `#8e8e93`.
- **Graph Accent & Deck Palette (`css/graph.css`, `js/graph/graph.js`):** `#00ff88` (`#0f8`) highlights the `#info` node inspector heading, close hover, and border (`rgba(0, 255, 136, 0.3)`). 3D deck clusters map to the 7-stop cool-blue/rose `LIVE_COLOR_MAP` HSLA palette with `#4facfe` fallback.
- **Surfaces & Hairlines:** `#000000` page canvas, `#05070d` terminal base (`--bg-color`), `rgba(17, 17, 17, 0.5)` terminal/timeline frosted backing, `rgba(30, 30, 33, 0.4)` volumetric glass card base, `rgba(44, 44, 46, 0.9)` `.content-block` card, `rgba(50, 50, 50, 0.4)` floating navigation dock, `rgba(109, 121, 155, 0.35)` primary hairline (`--border-color`), and `rgba(255, 255, 255, 0.06)` glass edge (`--glass-border`).

### Anki Qt WebView Add-ons

- **Inherit Anki Theme Tokens:** `animated_glass_background/web/glass_effect.js` layers ambient glow (`rgba(118, 183, 229, 0.4)`) beneath Anki's native tokens (`--canvas`, `--window-bg`, `--canvas-elevated`, `--field-bg`, `--border-subtle`, `--focus-border`, `--button-bg`) with dark (`#2d2d2d`, `rgba(40, 40, 42, 0.88)`) and light (`#ffffff`, `rgba(255, 255, 255, 0.94)`) fallbacks.
- **Review Heatmap (`review_heatmap/web/heatmap-shared.css`):** Transparent pill controls (`.hm-btn`) use `#808080` in light mode and `#c9d3da` under `body.nightMode` / `.night_mode`. Circular cell strokes use `rgba(0, 0, 0, 0.1)` in light mode and `rgba(255, 255, 255, 0.1)` in dark mode.
- **Unified Reviewer Counts (`unify_review_count_colors/__init__.py`):** Overrides `.new-count`, `.learn-count`, and `.review-count` in `ReviewerBottomBar` to `var(--text-fg, white)` to eliminate distracting color noise during review.

## Typography

- **Primary Web UI & Terminal (`JetBrains Mono`):** Self-hosted WOFF2 (`100`, `400`, `800` + italics in `css/base.css` and `css/terminal/base.css`; TTF medium in `css/graph.css` as `JetBrainsMono`), falling back to Apple/system sans (`-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif`).
- **Numeric Alignment:** Apply `font-variant-numeric: tabular-nums` on terminal crosshair readouts and numeric stats tables so columns stay aligned as values update.
- **Hierarchy:** `18px` semibold system sans for `/graph/` node headings (`#info h3`); `16px` bold uppercase gold (`1px` tracking) for `.table-title`; `13px` medium monospace (`0.5px` tracking) for `/graph/` timeline date and count labels; `12px` (`line-height: 1.6`) for terminal body and input; `11px` compact rows for `#transactionTable` and crosshair range headers; `12px` weight `100` (`1px` tracking) Helvetica/sans for fixed footers.
- **Icons:** Embedded Font Awesome 4.7.0 subset (`AnkiIcons` base64 WOFF in `css/base.css`, `css/terminal/base.css`, `css/graph.css`) so navigation and filter icons never make external font requests.
- **Anki Add-ons:** Inherit Anki's Qt WebView default font family and sizing; never override Anki's global card typography unless a user-configured add-on explicitly owns it.

## Layout

- **Page-Scoped Web Layouts:**
  - `/` (`css/main_index.css`): Full-viewport `100%` locked canvas (`overflow: hidden`) with desktop photographic backdrop (`main_background.{avif,webp,jpg}`) and mobile ambient video + `.quantum-widget` (`<= 768px`), top-right `.nav-container`, and bottom-centered `footer` + `.mobile-banner`.
  - `/graph/` (`css/graph.css`): Full-viewport `100vw x 100vh` WebGL `<canvas>`, top-centered `#timeline` (`width: 85%`, `max-width: 800px`, `top: 40px`), bottom-left `#info` card (`max-width: 450px`, full-width inset `20px` on `<= 768px`), and top-right `.nav-container`.
  - `/terminal/` (`css/terminal/base.css`, `css/terminal/responsive.css`): Centered `.transaction-container` (`max-width: min(1400px, 50vw)`, `margin: 48px auto 0`, `24px` vertical stack gap on `>= 769px`). `.chart-card` and `.table-responsive-container` clamp height to `min(clamp(320px, 50vh, 480px), calc(100vh - 260px))`. Below `768px`, `.desktop-terminal` and `.transaction-container` hide in favor of `.mobile-landing` ambient view, and form inputs enforce `16px` font size to prevent iOS Safari auto-zoom.
- **Breakpoints & Safe Areas:** `768px` divides mobile and desktop across all web pages; `1024px` lets `.table-responsive-container` expand to full intrinsic width. Separate backdrop painting from content clearance: mobile video layers and the terminal `body::before` backdrop extend through the top and bottom insets, while fixed bars (`.nav-container`, `footer`, `#currencyToggleContainer`) use the relevant `env(safe-area-inset-*)` offsets. Content margins and viewport-height calculations do not paint a backdrop.
- **Cross-Document View Transitions (`css/container.css`):** `@view-transition { navigation: auto; }` keeps `.nav-container` (`main-nav`), `footer` (`site-footer`), and `.custom-cursor--wrapper` (`custom-cursor`) snapped in place (`0s`) while cross-fading `root` over `0.18s`, disabled under `prefers-reduced-motion: reduce`.
- **Anki Add-on Injection:** `custom_background` injects full-bleed backgrounds via `body::before` at `z-index: -99` (`position: fixed`), keeping Deck Browser, Overview, Reviewer, and Toolbars interactive above it. `review_heatmap` uses a 3-column `.heatmap-controls` bar (`.alignleft`, `.aligncenter`, `.alignright`, `33.3333%` each).

## Elevation & Depth

- **Liquid Glass Panes (`.terminal`, `.chart-card`, `.table-responsive-container`, `#timeline`):** Layered translucent glass combining:
  1. Chromium SVG refraction lens (`js/ui/liquidGlassRefraction.js`) driven by `TABLE_GLASS_EFFECT.refraction` in `js/config.js` (`bezelWidth: 14–16`, `thickness: 28`, `ior: 1.52`, `abbeNumber: 32`, `magnification: 0.05`).
  2. Canvas 2D glass/spotlight/3D bevel renderer (`js/ui/tableGlassEffect.js`).
  3. CSS volumetric sheen (`rgba(30, 30, 33, 0.4)` with `160deg` specular gradient, `backdrop-filter: blur(36px) saturate(180%)` on cards/tables, `blur(24px) saturate(180%)` on `.terminal`, `blur(18px)` on `#timeline`, `border: none`, and multi-stop inset catchlight/occlusion `box-shadow` rims to prevent Safari `backdrop-filter` border bleed).
- **Floating Chrome ("The Obsidian Monolith", `css/container.css`):** Compact top-right `.nav-container` dock (`top: 16px`, `right: 20px`, `rgba(50, 50, 50, 0.4)`, `backdrop-filter: blur(10px)`, `box-shadow: 0 2px 6px rgba(0, 0, 0, 0.3)`), with `rgba(0, 0, 0, 0.5)` active pill backing.
- **Custom Cursor (`css/cursor.css`):** `20px` `#fff` `mix-blend-mode: difference` ring (`scale(3)` on hover) with `view-transition-name: custom-cursor` so it persists cleanly across page navigations.
- **Focus Visibility:** Keyboard focus uses a `2px solid rgba(255, 255, 255, 0.5)` ring (`outline-offset: -2px` inside panes/dock, `4px` on standalone footer links and `#timeline-slider`), or `2px solid var(--primary-color)` on interactive terminal table headers and chart legend toggles.
- **Qt WebView Glass (`animated_glass_background`):** Capped at `maxDpr: 0.5` and `maxFps: 20` by default to keep CPU usage minimal inside Anki's embedded Chromium engine.

## Shapes

- **Chart Cards:** `18px` radius on `.chart-card`.
- **Glass Panes & Graph Overlays:** `16px` radius on `.terminal`, `.table-responsive-container`, `#timeline`, and `#info`; `14px` on `.terminal-crosshair-panel`; `10px` on `.filter-dropdown`.
- **Standard Cards & Docks:** `8px` radius on `.content-block` and `css/table.css` table corners; `6px` on `.nav-container`, `#currencyToggleContainer`, and `enhance_main_window` `.tooltiptext`.
- **Micro-Elements & Pills:** `4px` on active dock icons, focus rings, and dropdown rows; `3px` on `#timeline-slider` track; `50%` / `999px` on `.hm-btn` pills, `#magnetic-thumb`, `.legend-color` dots, `.spinner`, and `.rh-shape-circle` heatmap cells.

## Components

- **Navigation Dock (`.nav-container`):** Fixed top-right horizontal pill bar (`3px` padding, `30px x 30px` icon hit targets) linking `/`, `/graph/`, and `/terminal/` with magnetic cursor feedback (`js/ui/magnetic_nav.js`) and `.is-current-page` active styling.
- **Terminal Pane (`.terminal`):** `16px` radius, `16px` padding, `270px` scrollable `role="log"` output history (`#terminalOutput`), bold green `lz@anki:~$` prompt prefix, and transparent borderless monospace input (`#terminalInput`).
- **Terminal Chart Card (`.chart-card`):** `18px` radius, `22px 24px 26px` padding, flex column (`min-height: 0`) wrapping `#runningAmountCanvas` and keyboard-accessible interactive `.chart-legend` dataset toggles (`role="button"`, `tabindex="0"`).
- **3D Graph Timeline & Node Inspector (`#timeline`, `#info`):** Top-floating frosted scrubber with `#date-top` / `#count-bottom` mono readouts and `#magnetic-thumb` (`20px`, `3px solid #fff` border); bottom-left high-contrast `#info` overlay with `#00ff88` accents.
- **Review Heatmap Widget (`review_heatmap/web/heatmap-shared.css`):** Centered D3/cal-heatmap calendar with `.heatmap-controls` 3-column header, transparent `.hm-btn` icon buttons, and square or circular (`.rh-shape-circle`) day cells.
- **Deck Browser Stats Columns (`enhance_main_window/defaultcss.css`):** Right-aligned `th.count` sortable column headers, `.number_cell` metrics hidden on expanded parent rows (`.openDeck .number_cell`), and black-on-white hover tooltips (`.tooltip .tooltiptext`).

## Do's and Don'ts

- **Do** reuse existing tokens in `css/terminal/base.css`, `js/config.js`, and Anki's native `--canvas`/`--text-fg`/`--border-subtle` CSS custom properties rather than inventing one-off palettes.
- **Do** support both light mode and `body.nightMode` / `.night_mode` in every Anki Qt WebView add-on stylesheet (`review_heatmap`, `animated_glass_background`, `enhance_main_window`, `custom_background`).
- **Do** keep web dashboard page styles isolated — terminal glass rules must not break `/` or `/graph/`, and web dashboard styles must never leak into Anki add-on directories.
- **Do** maintain accessible semantics on custom interactive widgets (`role="log"` + `aria-live="polite"` on terminal output, `role="button"` + `tabindex="0"` on legend toggles, visible `:focus-visible` outlines, and `prefers-reduced-motion` guards).
- **Do** regenerate AVIF/WebP background image tiers via `make images` (`tools/build_images.mjs`) whenever replacing a background JPEG.
- **Don't** add physical CSS `border` rules to `backdrop-filter` liquid-glass panes (`.terminal`, `.chart-card`, `.table-responsive-container`); use inset `box-shadow` rims to avoid Safari backdrop bleed.
- **Don't** introduce light mode on the web dashboard, external icon/font CDN dependencies, or build-step CSS frameworks (e.g., Tailwind).
- **Don't** edit vendored add-on assets (`review_heatmap/libaddon/`, `js/vendor/`, `assets/vendor/`, `*.min.{js,css}`).
- **Don't** merge visual defaults (glass refraction, Qt WebView overlays, graph lighting) without human visual review in the live browser or Anki desktop app.
