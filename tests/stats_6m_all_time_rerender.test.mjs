import assert from "assert";
import fs from "fs";
import { JSDOM } from "jsdom";
import path from "path";
import { fileURLToPath } from "url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const injectedJsPath = path.join(
  __dirname,
  "../stats_page_customizer/injected.js",
);
const injectedJs = fs.readFileSync(injectedJsPath, "utf-8");
const wait = (milliseconds) =>
  new Promise((resolve) => setTimeout(resolve, milliseconds));
const nativeRanges = [
  { value: "0", label: "1 month" },
  { value: "1", label: "3 months" },
  { value: "2", label: "1 year" },
  { value: "3", label: "All time" },
];

function learnedSection() {
  return `<section id="learned">
    <h2 class="graph-title">学習</h2>
    <div class="radio-group">
      <label><input type="radio" name="learned-range" value="0">1 month</label>
      <label><input type="radio" name="learned-range" value="1">3 months</label>
      <label><input type="radio" name="learned-range" value="2">1 year</label>
      <label><input id="learned-all-time" type="radio" name="learned-range" value="3">All time</label>
    </div>
  </section>`;
}

function dueSection() {
  return `<section id="due">
    <h2 class="graph-title">Due</h2>
    <div class="radio-group">
      <label><input type="radio" name="due-range" value="0">1 month</label>
      <label><input type="radio" name="due-range" value="1">3 months</label>
      <label><input type="radio" name="due-range" value="2">1 year</label>
      <label><input type="radio" name="due-range" value="3">All time</label>
    </div>
  </section>`;
}

function pageHtml({ includeRangeBox = true, includeDue = false } = {}) {
  const rangeBox = includeRangeBox
    ? `<div class="range-box">
        <label><input type="radio" name="range" value="1">1 year</label>
        <label><input type="radio" name="range" value="2" checked>All time</label>
      </div>`
    : "";
  return `<html><body>
    ${rangeBox}
    ${learnedSection()}
    ${includeDue ? dueSection() : ""}
    <label id="unrelated"><input type="radio" name="unrelated" value="3">Unrelated</label>
  </body></html>`;
}

function createPage(options = {}) {
  const dom = new JSDOM(pageHtml(options), { runScripts: "dangerously" });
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

  window.fetch = options.fetchImpl
    ? options.fetchImpl(window)
    : () => Promise.resolve(new window.Response(new Uint8Array([0]).buffer));

  if (options.frameworkSync) {
    const rangeBox = document.querySelector(".range-box");
    rangeBox.addEventListener("click", (event) => {
      const radio = event.target.closest("input[type='radio']");
      if (!radio) return;
      const graphValue = { 0: "0", 1: "2", 2: "3" }[radio.value];
      for (const group of document.querySelectorAll(".radio-group")) {
        for (const input of group.querySelectorAll("input[type='radio']")) {
          input.checked = input.value === graphValue;
        }
      }
    });
  }

  if (options.rangeBoxFetch) {
    for (const input of document.querySelectorAll(".range-box input")) {
      input.addEventListener("click", () => {
        window.fetch("graph", {
          method: "POST",
          body: new Uint8Array([0x10, 0x01]),
        });
      });
    }
  }

  const inject = () => {
    const script = document.createElement("script");
    script.textContent = injectedJs;
    document.body.appendChild(script);
  };
  for (let index = 0; index < (options.injections || 1); index++) inject();

  return { window, document, inject };
}

async function withPage(options, run) {
  const page = createPage(options);
  try {
    await run(page);
  } finally {
    page.window.close();
  }
}

function nativeRadio(document, value, section = "#learned") {
  return document.querySelector(
    `${section} input[type='radio'][value='${value}']:not([data-six-month-radio])`,
  );
}

function assertNativeSelection(
  document,
  value,
  section = "#learned",
  sixMonthChecked = false,
) {
  const natives = document.querySelectorAll(
    `${section} input[type='radio']:not([data-six-month-radio])`,
  );
  assert.strictEqual(natives.length, 4);
  for (const radio of natives) {
    assert.strictEqual(
      radio.checked,
      radio.value === value,
      `${section} range ${radio.value} has incorrect checked state`,
    );
  }
  assert.strictEqual(
    document.querySelector(`${section} [data-six-month-radio]`).checked,
    sixMonthChecked,
  );
}

async function activateSixMonth(page) {
  await wait(100);
  const sixRadio = page.document.querySelector(
    "#learned [data-six-month-radio]",
  );
  assert.ok(sixRadio, "six-month control should exist");
  sixRadio.click();
  await wait(450);
  assert.strictEqual(page.window.__scSixMonthMode, true);
  assert.strictEqual(sixRadio.checked, true);
  assertNativeSelection(page.document, "", "#learned", true);
}

async function clickNativeAndVerify(page, value, target = "input") {
  const radio = nativeRadio(page.document, value);
  if (target === "label") radio.closest("label").click();
  else radio.click();
  await wait(650);
  assert.strictEqual(page.window.__scSixMonthMode, false);
  assertNativeSelection(page.document, value);
}

function cloneNativeInputs(document, section = "#learned") {
  const radios = document.querySelectorAll(
    `${section} input[type='radio']:not([data-six-month-radio])`,
  );
  for (const radio of radios) radio.replaceWith(radio.cloneNode(true));
}

const tests = [];
function test(name, run) {
  tests.push({ name, run });
}

for (const target of ["input", "label"]) {
  for (const range of nativeRanges) {
    test(`cloned inputs: ${range.label} via ${target}`, async () => {
      await withPage({}, async (page) => {
        await activateSixMonth(page);
        cloneNativeInputs(page.document);
        await wait(100);
        await clickNativeAndVerify(page, range.value, target);

        if (target === "input") {
          page.document
            .querySelector("#learned [data-six-month-radio]")
            .click();
          await wait(450);
          assert.strictEqual(page.window.__scSixMonthMode, true);
          await clickNativeAndVerify(page, range.value);
        }
      });
    });
  }
}

test("cloned radio group preserves exit and re-entry", async () => {
  await withPage({}, async (page) => {
    await activateSixMonth(page);
    const group = page.document.querySelector("#learned .radio-group");
    group.replaceWith(group.cloneNode(true));
    await wait(100);
    await clickNativeAndVerify(page, "3");

    page.document.querySelector("#learned [data-six-month-radio]").click();
    await wait(450);
    assert.strictEqual(page.window.__scSixMonthMode, true);
    assert.strictEqual(
      page.document.querySelector("#learned [data-six-month-radio]").checked,
      true,
    );
  });
});

test("full graph replacement restores handlers and selection", async () => {
  await withPage({}, async (page) => {
    await activateSixMonth(page);
    page.document.querySelector("#learned").outerHTML = learnedSection();
    await wait(100);
    assert.strictEqual(
      page.document.querySelectorAll("#learned [data-six-month-label]").length,
      1,
    );
    await clickNativeAndVerify(page, "2", "label");
  });
});

test("graph replacement during delayed restore uses the latest DOM", async () => {
  await withPage({}, async (page) => {
    await activateSixMonth(page);
    nativeRadio(page.document, "1").click();
    page.document.querySelector("#learned").outerHTML = learnedSection();
    await wait(650);
    assert.strictEqual(page.window.__scSixMonthMode, false);
    assertNativeSelection(page.document, "1");
  });
});

test("missing global range box still restores local selection", async () => {
  await withPage({ includeRangeBox: false }, async (page) => {
    await activateSixMonth(page);
    cloneNativeInputs(page.document);
    await wait(100);
    await clickNativeAndVerify(page, "0");
  });
});

test("fetch completion restores before the fallback timer", async () => {
  await withPage(
    {
      rangeBoxFetch: true,
      fetchImpl: (window) => () =>
        new Promise((resolve) => {
          setTimeout(
            () => resolve(new window.Response(new Uint8Array([0]).buffer)),
            10,
          );
        }),
    },
    async (page) => {
      await activateSixMonth(page);
      nativeRadio(page.document, "2").click();
      await wait(200);
      assert.strictEqual(page.window.__scSixMonthMode, false);
      assertNativeSelection(page.document, "2");
    },
  );
});

test("unrelated radios do not leave six-month mode", async () => {
  await withPage({}, async (page) => {
    await activateSixMonth(page);
    page.document.querySelector("#unrelated input").click();
    await wait(100);
    assert.strictEqual(page.window.__scSixMonthMode, true);
    assert.strictEqual(
      page.document.querySelector("#learned [data-six-month-radio]").checked,
      true,
    );
  });
});

test("repeated injection keeps one control and working handlers", async () => {
  await withPage({ injections: 5 }, async (page) => {
    await activateSixMonth(page);
    assert.strictEqual(
      page.document.querySelectorAll("#learned [data-six-month-label]").length,
      1,
    );
    cloneNativeInputs(page.document);
    await wait(100);
    await clickNativeAndVerify(page, "1");

    page.document.querySelector("#learned [data-six-month-radio]").click();
    await wait(450);
    assert.strictEqual(page.window.__scSixMonthMode, true);
    await clickNativeAndVerify(page, "3");
  });
});

test("Learned restoration does not overwrite Due", async () => {
  await withPage({ includeDue: true, frameworkSync: true }, async (page) => {
    await activateSixMonth(page);
    cloneNativeInputs(page.document);
    cloneNativeInputs(page.document, "#due");
    await wait(100);
    await clickNativeAndVerify(page, "1");
    assertNativeSelection(page.document, "3", "#due");
  });
});

test("latest native range wins during a pending restore", async () => {
  await withPage({}, async (page) => {
    await activateSixMonth(page);
    nativeRadio(page.document, "1").click();
    await wait(50);
    nativeRadio(page.document, "2").click();
    await wait(650);
    assert.strictEqual(page.window.__scSixMonthMode, false);
    assertNativeSelection(page.document, "2");
  });
});

test("re-entry cancels a pending native-range restore", async () => {
  await withPage({}, async (page) => {
    await activateSixMonth(page);
    nativeRadio(page.document, "3").click();
    await wait(50);
    page.document.querySelector("#learned [data-six-month-radio]").click();
    await wait(650);
    assert.strictEqual(page.window.__scSixMonthMode, true);
    assert.strictEqual(
      page.document.querySelector("#learned [data-six-month-radio]").checked,
      true,
    );
    assertNativeSelection(page.document, "", "#learned", true);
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

assert.strictEqual(tests.length, 18);
assert.strictEqual(failures, 0, `${failures} corner-case scenarios failed`);
console.log(`All ${tests.length} six-month range corner cases passed`);
