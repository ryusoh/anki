import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { test } from "node:test";
import { runInContext } from "node:vm";
import { JSDOM } from "jsdom";

const [highlight, clear] = JSON.parse(
  execFileSync(
    "python3",
    [
      "-c",
      `
import conftest, json
from types import SimpleNamespace as NS
from highlight_search_matches import editor_integration as h
class Browser:
    pass
h.Browser = Browser
scripts = []
editor = NS(parentWindow=Browser(), web=NS(eval=scripts.append))
for query in ['needle', 'deck:Default']:
    editor.parentWindow.form = NS(searchEdit=NS(currentText=lambda: query))
    h.on_editor_did_load_note(editor)
print(json.dumps(scripts))
`,
    ],
    { encoding: "utf8" },
  ),
);

function editor() {
  const dom = new JSDOM("<anki-editable></anki-editable>", {
    runScripts: "outside-only",
  });
  const { window } = dom;
  const root = window.document
    .querySelector("anki-editable")
    .attachShadow({ mode: "open" });
  window.CSS = { highlights: new Map() };
  window.Highlight = class extends Array {};
  const tasks = new Map();
  let time = 0;
  let id = 0;
  window.setTimeout = (fn, ms) => {
    tasks.set(++id, { fn, at: time + ms });
    return id;
  };
  window.clearTimeout = (key) => tasks.delete(key);
  function advance(ms) {
    const until = time + ms;
    while (tasks.size) {
      const [key, next] = [...tasks].sort((a, b) => a[1].at - b[1].at)[0];
      if (next.at > until) break;
      tasks.delete(key);
      time = next.at;
      next.fn();
    }
    time = until;
  }
  let scans = 0;
  const walk = window.document.createTreeWalker.bind(window.document);
  window.document.createTreeWalker = (...args) => {
    scans++;
    return walk(...args);
  };
  const run = (script) => runInContext(script, dom.getInternalVMContext());
  return { window, root, tasks, advance, run, scans: () => scans };
}

test("unchanged miss walks a rendered field once and releases the observer", async () => {
  const e = editor();
  e.root.textContent = "no match";
  e.run(highlight);
  e.advance(3000);
  e.root.textContent = "needle";
  await Promise.resolve();
  e.advance(500);
  assert.equal(e.scans(), 1);
  assert.equal(e.tasks.size, 0);
  assert.equal(e.window.CSS.highlights.size, 0);
});

test("late fields highlight and an empty search cancels old work and styling", async () => {
  const e = editor();
  e.run(highlight);
  e.advance(150);
  e.root.textContent = "needle";
  await Promise.resolve();
  e.advance(300);
  assert.equal(e.window.CSS.highlights.get("hsm").length, 1);
  e.run(clear);
  assert.equal(e.window.CSS.highlights.size, 0);
  assert.equal(e.window.document.getElementById("hsm-style"), null);
  e.run(highlight);
  e.run(clear);
  e.advance(3000);
  assert.equal(e.window.CSS.highlights.size, 0);
  assert.equal(e.tasks.size, 0);
});
