#!/usr/bin/env node
// Guard: Node must be >= 24.9.0 when using jsdom >= 27.0.1.
//
// jsdom 27.0.1+ depends on ESM-only transitive packages (parse5@8,
// html-encoding-sniffer@6 / @exodus/bytes, etc.) that Jest's CJS require()
// can only load natively on Node >= 24.9. See docs/js-testing.md (jsdom
// version constraint section).
//
// Kept in a file (not an inline `node -e ' \ ...'` Makefile recipe) to avoid
// the make 3.81 vs 4.x backslash-continuation trap pinned by
// tests/test_makefile_no_inline_multiline_scripts.py.

const MIN_NODE = [24, 9, 0];
const rawVersion = process.argv[2] ?? process.versions.node;
const parsed = rawVersion.split(".").map((part) => Number.parseInt(part, 10));

function isSupported(parts) {
  if (parts.length < 2 || parts.slice(0, 2).some(Number.isNaN)) {
    return false;
  }
  const [major, minor, patch = 0] = parts;
  const [minMajor, minMinor, minPatch] = MIN_NODE;
  if (major !== minMajor) {
    return major > minMajor;
  }
  if (minor !== minMinor) {
    return minor > minMinor;
  }
  return patch >= minPatch;
}

if (!isSupported(parsed)) {
  console.error(
    `Node ${rawVersion} is below the required >= ${MIN_NODE.join(".")} floor for jsdom 27.4.0+.`,
  );
  console.error(
    "Jest cannot synchronously require() ESM-only transitive deps on Node < 24.9 -",
  );
  console.error("see docs/js-testing.md (jsdom version constraint section).");
  process.exit(1);
}
