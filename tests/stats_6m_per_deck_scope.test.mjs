import assert from "assert";
import fs from "fs";
import { JSDOM } from "jsdom";
import path from "path";
import { fileURLToPath } from "url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const injectedJs = fs.readFileSync(
  path.join(__dirname, "../stats_page_customizer/injected.js"),
  "utf-8",
);
const wait = (milliseconds) =>
  new Promise((resolve) => setTimeout(resolve, milliseconds));
const nativeRanges = [
  { value: "0", label: "1 month" },
  { value: "1", label: "3 months" },
  { value: "2", label: "1 year" },
  { value: "3", label: "All time" },
];
const graphs = [
  { selector: "#due", title: "Due" },
  { selector: "#learned", title: "学習" },
];

function graphSection({ selector, title }) {
  const name = selector.slice(1);
  return `<section id="${name}">
    <h2 class="graph-title">${title}</h2>
    <div class="radio-group">
      <label><input type="radio" name="${name}-range" value="0">1 month</label>
      <label><input type="radio" name="${name}-range" value="1">3 months</label>
      <label><input type="radio" name="${name}-range" value="2">1 year</label>
      <label><input type="radio" name="${name}-range" value="3">All time</label>
    </div>
  </section>`;
}

function pageHtml(initialScope) {
  const deckChecked = initialScope === "deck" ? "checked" : "";
  const collectionChecked = initialScope === "collection" ? "checked" : "";
  const search =
    initialScope === "collection"
      ? ""
      : initialScope === "custom"
        ? 'deck:"Japanese"'
        : "deck:current";
  return `<html><body>
    <div class="range-box">
      <div id="scope-controls">
        <label><input id="scope-deck" type="radio" name="scope" value="1" ${deckChecked}>Deck</label>
        <label><input id="scope-collection" type="radio" name="scope" value="2" ${collectionChecked}>Collection</label>
        <input id="statisticsSearchText" type="text" value="${search.replace(/"/g, "&quot;")}">
      </div>
      <div id="history-controls">
        <label><input id="history-year" type="radio" name="history" value="1">1 year</label>
        <label><input id="history-all" type="radio" name="history" value="2" checked>All history</label>
      </div>
    </div>
    ${graphs.map(graphSection).join("")}
  </body></html>`;
}

function expectedSearch(scope) {
  if (scope === "collection") return "";
  if (scope === "custom") return 'deck:"Japanese"';
  return "deck:current";
}

function createPage(options = {}) {
  const initialScope = options.initialScope || "deck";
  const dom = new JSDOM(pageHtml(initialScope), { runScripts: "dangerously" });
  const { window } = dom;
  const { document } = window;

  window.Response = class {
    constructor(body, init = {}) {
      this.body = body;
      this.status = init.status || 200;
      this.statusText = init.statusText || "";
      this.headers = init.headers;
    }

    arrayBuffer() {
      return Promise.resolve(this.body);
    }
  };
  window.fetch = () => {
    const respond = () =>
      Promise.resolve(new window.Response(new Uint8Array([0]).buffer));
    return options.fetchDelay
      ? new Promise((resolve) =>
          setTimeout(() => respond().then(resolve), options.fetchDelay),
        )
      : respond();
  };

  const selectScope = (scope) => {
    document.getElementById("statisticsSearchText").value =
      scope === "deck" ? "deck:current" : "";
  };
  document
    .getElementById("scope-deck")
    .addEventListener("click", () => selectScope("deck"));
  document
    .getElementById("scope-collection")
    .addEventListener("click", () => selectScope("collection"));

  if (options.historyFetch) {
    for (const input of document.querySelectorAll("#history-controls input")) {
      input.addEventListener("click", () => {
        window.fetch("graph", {
          method: "POST",
          body: new Uint8Array([0x10, 0x01]),
        });
      });
    }
  }

  const script = document.createElement("script");
  script.textContent = injectedJs;
  document.body.appendChild(script);
  return { window, document, initialScope };
}

async function withPage(options, run) {
  const page = createPage(options);
  try {
    await run(page);
  } finally {
    page.window.close();
  }
}

function nativeRadio(document, graph, value) {
  return document.querySelector(
    `${graph.selector} input[value='${value}']:not([data-six-month-radio])`,
  );
}

function assertScope(page, scope = page.initialScope) {
  assert.strictEqual(
    page.document.getElementById("statisticsSearchText").value,
    expectedSearch(scope),
    "the graph request scope changed",
  );
  assert.strictEqual(
    page.document.getElementById("scope-collection").checked,
    scope === "collection",
    "Collection radio has incorrect checked state",
  );
  assert.strictEqual(
    page.document.getElementById("scope-deck").checked,
    scope === "deck",
    "Deck radio has incorrect checked state",
  );
}

function assertNativeSelection(document, graph, value) {
  for (const radio of document.querySelectorAll(
    `${graph.selector} input:not([data-six-month-radio])`,
  )) {
    assert.strictEqual(radio.checked, radio.value === value);
  }
}

async function activateSixMonth(page, graph) {
  await wait(100);
  assertScope(page);
  page.document.querySelector(`${graph.selector} [data-six-month-radio]`).click();
  await wait(450);
  assert.strictEqual(page.window.__scSixMonthMode, true);
  assertScope(page);
}

function cloneNativeInputs(document, graph) {
  const radios = document.querySelectorAll(
    `${graph.selector} input:not([data-six-month-radio])`,
  );
  for (const radio of radios) radio.replaceWith(radio.cloneNode(true));
}

async function exitSixMonth(page, graph, range, target) {
  const radio = nativeRadio(page.document, graph, range.value);
  if (target === "label") radio.closest("label").click();
  else radio.click();
  await wait(650);
  assert.strictEqual(page.window.__scSixMonthMode, false);
  assertNativeSelection(page.document, graph, range.value);
  assertScope(page);
}

const tests = [];
function test(name, run) {
  tests.push({ name, run });
}

for (const graph of graphs) {
  test(`${graph.title}: entering six months preserves deck scope`, async () => {
    await withPage({}, (page) => activateSixMonth(page, graph));
  });

  for (const target of ["input", "label"]) {
    for (const range of nativeRanges) {
      test(
        `${graph.title}: six months to ${range.label} via ${target} preserves deck scope`,
        async () => {
          await withPage({}, async (page) => {
            await activateSixMonth(page, graph);
            if (target === "label") {
              cloneNativeInputs(page.document, graph);
              await wait(100);
            }
            await exitSixMonth(page, graph, range, target);
          });
        },
      );
    }
  }
}

for (const graph of graphs) {
  test(`${graph.title}: custom deck search survives delayed fetch fallback`, async () => {
    await withPage(
      { initialScope: "custom", historyFetch: true, fetchDelay: 700 },
      async (page) => {
        await activateSixMonth(page, graph);
        await nativeRadio(page.document, graph, "2").click();
        await wait(1500);
        assertNativeSelection(page.document, graph, "2");
        assertScope(page);
      },
    );
  });
}

test("fetch completion preserves deck scope before fallback", async () => {
  await withPage({ historyFetch: true, fetchDelay: 10 }, async (page) => {
    await activateSixMonth(page, graphs[0]);
    await exitSixMonth(page, graphs[0], nativeRanges[2], "input");
  });
});

test("ordinary collection stats remain in collection scope", async () => {
  await withPage({ initialScope: "collection" }, async (page) => {
    await activateSixMonth(page, graphs[0]);
    await exitSixMonth(page, graphs[0], nativeRanges[2], "input");
  });
});

test("initial injection preserves deck scope", async () => {
  await withPage({}, async (page) => {
    await wait(650);
    assertScope(page);
    assert.strictEqual(page.document.getElementById("history-all").checked, true);
  });
});

let failures = 0;
for (const { name, run } of tests) {
  try {
    await run();
    console.log(`PASS ${name}`);
  } catch (error) {
    failures++;
    console.error(`FAIL ${name}: ${error.stack}`);
  }
}

assert.strictEqual(tests.length, 23);
assert.strictEqual(failures, 0, `${failures} per-deck scope scenarios failed`);
console.log(`All ${tests.length} per-deck range-scope corner cases passed`);
