import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";

const ROOT_DIR = resolve(process.cwd());
const readRepoFile = (relativePath) =>
  readFileSync(join(ROOT_DIR, relativePath), "utf8");

const listCssFiles = (dir) => {
  const results = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const fullPath = join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...listCssFiles(fullPath));
    } else if (entry.name.endsWith(".css")) {
      results.push(relative(ROOT_DIR, fullPath).replace(/\\/g, "/"));
    }
  }
  return results;
};

test("nav dock and currency dock share symmetric top and horizontal edge insets", () => {
  const toggleCss = readRepoFile("css/toggle.css");
  const navCss = readRepoFile("css/container.css");

  const toggleBlock = toggleCss.match(/#currencyToggleContainer\s*\{([^}]*)\}/);
  const navBlock = navCss.match(/\.container,\s*\.nav-container\s*\{([^}]*)\}/);
  assert.ok(toggleBlock, "#currencyToggleContainer block must exist");
  assert.ok(navBlock, ".container, .nav-container block must exist");

  const toggleTop = toggleBlock[1].match(/\btop:\s*([^;]+);/)?.[1]?.trim();
  const navTop = navBlock[1].match(/\btop:\s*([^;]+);/)?.[1]?.trim();
  const toggleLeft = toggleBlock[1].match(/\bleft:\s*([^;]+);/)?.[1]?.trim();
  const navRight = navBlock[1].match(/\bright:\s*([^;]+);/)?.[1]?.trim();

  assert.strictEqual(toggleTop, "16px");
  assert.strictEqual(navTop, "16px");
  assert.strictEqual(toggleLeft, "20px");
  assert.strictEqual(navRight, "20px");
  assert.strictEqual(toggleTop, navTop);
  assert.strictEqual(toggleLeft, navRight);
});

test("custom cursor stays persistent across view transitions", () => {
  const cursorCss = readRepoFile("css/cursor.css");
  const navCss = readRepoFile("css/container.css");

  assert.match(
    cursorCss,
    /\.custom-cursor--wrapper\s*\{[\s\S]*?view-transition-name:\s*custom-cursor;/,
  );
  assert.match(navCss, /::view-transition-group\(custom-cursor\)/);
});

test("no other stylesheet overrides nav or currency dock edge coordinates", () => {
  const otherCssFiles = listCssFiles(join(ROOT_DIR, "css")).filter(
    (file) => file !== "css/container.css" && file !== "css/toggle.css",
  );
  const overridePattern =
    /(?:#currencyToggleContainer|\.nav-container)[^{]*\{[^}]*\b(?:top|left|right)\s*:/;

  for (const file of otherCssFiles) {
    assert.doesNotMatch(readRepoFile(file), overridePattern);
  }
});
