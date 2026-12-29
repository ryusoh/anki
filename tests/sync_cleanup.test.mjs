import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

const source = readFileSync(
  new URL("../sync_cleanup/chromium.py", import.meta.url),
  "utf8",
);
const script = source.match(/_COLLECT = """([\s\S]*?)"""/)[1];

test("the cleanup script is inert on a card or editor document", () => {
  runInNewContext(script, { location: { protocol: "http:" } });
});

test("the windowless helper requests only GC and waits for its own reply", () => {
  const events = [];
  const context = {
    location: { protocol: "devtools:" },
    window: {
      stop: () => events.push("stop"),
      close: () => events.push("close"),
    },
    DevToolsAPI: {},
    InspectorFrontendHost: {
      sendMessageToBackend: (message) => events.push(JSON.parse(message)),
    },
  };
  runInNewContext(script, context);
  const { dispatchMessage } = context.DevToolsAPI;
  dispatchMessage({ method: "Page.loadEventFired" });
  assert.deepEqual(events, [
    "stop",
    { id: 1, method: "HeapProfiler.collectGarbage", params: {} },
  ]);
  dispatchMessage(JSON.stringify({ id: 1, result: {} }));
  assert.equal(events.at(-1), "close");
});
