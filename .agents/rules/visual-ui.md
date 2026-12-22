---
paths:
  - "**/*.css"
  - "**/*.html"
  - "js/ui/**"
  - "js/graph/**"
  - "DESIGN.md"
---

# Visual, CSS & Qt WebView Rules

- **Read `DESIGN.md` first** before changing UI, CSS, Canvas/WebGL, or Qt WebView styling — it defines the web dashboard's dark-only palette, liquid-glass conventions, and light/`nightMode` tokens for Anki add-ons.
- **Token & style gates:** Validate tokens and WCAG contrast with `make design-check`, lint CSS with `make lint-css`, and format with `make fmt`.
- **Qt WebView & objectivity:** Add-ons render into Anki's Qt WebView; unit tests cannot observe colour, glass refraction, spacing, or layout. Report objectively verifiable facts (DOM attribute, `aria-label`, passing test) and leave aesthetic judgment to the user. A PR whose payoff is visual is a draft marked "visual review required by a human."
- **Site background images:** Run `make images` (`tools/build_images.mjs`) to rebuild AVIF/WebP tiers after replacing any listed JPEG.
- **Mobile viewport invariants:** Keep `viewport-fit=cover` across `index.html`, `graph/index.html`, and `terminal/index.html` (required for `env(safe-area-inset-*)`; leave `user-scalable=no` as-is), and preserve `terminal/index.html`'s local `JetBrainsMono-Regular.woff2` preload; guarded by `tools/test_mobile_invariants.py`.
