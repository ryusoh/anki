import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { JSDOM } from "jsdom";

const source = readFileSync(
  new URL("../enhance_main_window/deckbrowser.js", import.meta.url),
  "utf8",
);

for (const deferred of [true, false]) {
  test(`Decks registers drag targets once with ${deferred ? "deferred" : "synchronous"} jQuery`, () => {
    const { window } = new JSDOM("<!doctype html>", {
      runScripts: "outside-only",
    });
    const calls = [];
    const drops = new Map();
    const messages = [];
    window.pycmd = (command) => messages.push(command);

    function jquery(target) {
      if (typeof target === "function") return target();
      if (typeof target === "object") return { attr: (key) => target[key] };
      return {
        draggable: (options) => calls.push([target, options.delay]),
        droppable: (options) => drops.set(target, options.drop),
      };
    }

    if (!deferred) window.$ = window.jQuery = jquery;
    window.eval(source);
    if (deferred) {
      assert.equal(calls.length, 0);
      window.$ = window.jQuery = jquery;
    }
    window.document.dispatchEvent(new window.Event("DOMContentLoaded"));
    window.document.dispatchEvent(new window.Event("DOMContentLoaded"));

    assert.deepEqual(calls, [
      ["tr.deck", 200],
      ["th.count", 200],
    ]);
    const ui = { draggable: jquery({ id: "10", colpos: "2" }) };
    drops.get("tr.deck").call({ id: "20" }, null, ui);
    drops.get("tr.top-level-drag-row").call({}, null, ui);
    drops.get("th.count").call({ colpos: "1" }, null, ui);
    assert.deepEqual(messages, ["drag:10,20", "drag:10,", "dragColumn:2,1"]);
    window.close();
  });
}
