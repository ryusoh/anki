import { test } from "node:test";
import assert from "node:assert/strict";
import { createGraphRenderer } from "../js/graph/renderer.js";

class Renderer {
  constructor(options) {
    this.options = options;
    this.domElement = options.canvas ?? {};
  }
  setSize(width, height, style) {
    Object.assign(this.domElement, { width, height, style });
  }
}

test("the graph uses direct rendering without OffscreenCanvas", (t) => {
  const view = createGraphRenderer(Renderer);
  assert.equal(view.canvas, view.renderer.domElement);
  view.resize(800, 600);
  assert.equal(view.canvas.width, 800);
  assert.equal(view.canvas.height, 600);
  assert.equal(view.renderer.options.antialias, true);
  const next = t.mock.fn();
  const draw = t.mock.fn();
  view.render(10, draw, next);
  assert.deepEqual(draw.mock.calls[0].arguments, [0, 10]);
  assert.equal(next.mock.callCount(), 1);
});

function setupDisplay(t) {
  const events = [];
  const fence = {};
  const gl = {
    TIMEOUT_EXPIRED: 1,
    fenceSync: () => fence,
    flush: () => events.push("flush"),
    clientWaitSync(sync, flags, timeout) {
      assert.equal(sync, fence);
      assert.equal(timeout, 0);
      events.push("poll");
      return events.length === 2 ? 1 : 2;
    },
    deleteSync(sync) {
      assert.equal(sync, fence);
      events.push("delete");
    },
    isContextLost: () => false,
  };
  const bitmap = {};
  const display = {
    transferFromImageBitmap(image) {
      assert.equal(image, bitmap);
      events.push("display");
    },
  };
  const canvas = { getContext: () => display };
  globalThis.document = { createElement: () => canvas };
  globalThis.OffscreenCanvas = class {
    getContext(name, attrs) {
      assert.equal(name, "webgl2");
      assert.equal(attrs.antialias, true);
      assert.equal(attrs.alpha, false);
      assert.equal(attrs.preserveDrawingBuffer, true);
      return gl;
    }
    transferToImageBitmap() {
      return bitmap;
    }
  };
  t.after(() => {
    delete globalThis.document;
    delete globalThis.OffscreenCanvas;
  });
  const timers = [];
  t.mock.method(globalThis, "setTimeout", (fn) => timers.push(fn));
  let now = 0;
  t.mock.method(performance, "now", () => now);
  const view = createGraphRenderer(Renderer);
  assert.equal(view.canvas, canvas);
  view.resize(390, 844);
  assert.equal(view.canvas.width, 390);
  assert.equal(view.renderer.domElement.height, 844);
  assert.equal(view.renderer.domElement.style, false);
  const batches = [];
  const draw = (start, end) => batches.push([start, end]);
  const poll = (ms = 0) => {
    now += ms;
    timers.shift()();
  };
  return { view, draw, poll, batches, events, gl };
}

test("the graph displays a complete frame after the last GPU fence signals", (t) => {
  const { view, draw, poll, batches, events } = setupDisplay(t);
  view.render(9000, draw, () => events.push("next"));
  poll();
  assert.deepEqual(events, ["flush", "poll"]);
  assert.deepEqual(batches, [[0, 8192]]);
  poll();
  assert.deepEqual(batches, [
    [0, 8192],
    [8192, 9000],
  ]);
  assert.equal(events.includes("display"), false);
  poll();
  assert.deepEqual(events, [
    "flush",
    "poll",
    "poll",
    "delete",
    "flush",
    "poll",
    "delete",
    "display",
    "next",
  ]);
});

test("resize cancels the remaining batches without presenting a partial frame", (t) => {
  const { view, draw, poll, batches, events } = setupDisplay(t);
  view.render(40000, draw, (painted) => events.push(painted));
  view.resize(1440, 900);
  poll();
  assert.deepEqual(events, ["flush", "delete", false]);
  assert.equal(batches.length, 1);
});

test("context loss skips presentation even for an empty graph", (t) => {
  const { view, gl, draw, poll, batches, events } = setupDisplay(t);
  gl.isContextLost = () => true;
  view.render(0, draw, (painted) => events.push(painted));
  poll();
  poll();
  assert.deepEqual(events, ["flush", "poll", "poll", "delete", false]);
  assert.deepEqual(batches.at(-1), [0, 0]);
});

test("fast draws grow and slow draws shrink without dropping edges", (t) => {
  const { view, draw, poll, batches } = setupDisplay(t);
  const done = t.mock.fn();
  view.render(34000, draw, done);
  poll();
  poll(8);
  poll(80);
  poll(80);
  poll(80);
  assert.deepEqual(batches, [
    [0, 8192],
    [8192, 24576],
    [24576, 32768],
    [32768, 34000],
  ]);
  assert.deepEqual(done.mock.calls[0].arguments, [true]);
});
