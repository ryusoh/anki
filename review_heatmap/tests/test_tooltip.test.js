import { describe, it, expect, beforeEach, jest } from "@jest/globals";
import { JSDOM } from "jsdom";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const d3Code = fs.readFileSync(
  path.join(__dirname, "../web/d3.min.js"),
  "utf8",
);
const rhCode = fs.readFileSync(
  path.join(__dirname, "../web/anki-review-heatmap.js"),
  "utf8",
);

describe("Heatmap hover tooltip HTML tags", () => {
  let dom;
  let window;
  let document;

  beforeEach(() => {
    dom = new JSDOM(
      `<!DOCTYPE html>
      <html>
        <head>
          <style></style>
        </head>
        <body>
          <div class="rh-container rh-view-overview">
            <div class="heatmap">
              <div id="cal-heatmap"></div>
            </div>
          </div>
        </body>
      </html>`,
      {
        url: "http://127.0.0.1:8080/",
        runScripts: "outside-only",
      },
    );
    window = dom.window;
    document = window.document;

    // Mock globals required by the scripts
    window.pycmd = () => {};

    // Load D3 and Review Heatmap JS
    window.eval(d3Code);
    window.eval(rhCode);
  });

  afterEach(() => {
    if (dom) {
      dom.window.close();
    }
  });

  it.each(["year", "month"])(
    "indexes visible days once per %s update, including leap day",
    (domain) => {
      const calendar = new window.CalHeatMap();
      const start = new window.Date(2024, 1, 1);
      const day = (month, date, hour = 0) =>
        new window.Date(2024, month, date, hour).getTime() / 1000;
      calendar.init({
        start,
        domain,
        subDomain: "day",
        range: domain === "year" ? 1 : 2,
        displayLegend: false,
        tooltip: true,
        data: { [day(1, 29)]: 2, [day(2, 10)]: 3 },
      });
      const lookup = (ts) =>
        Array.from(document.querySelectorAll(".graph-rect")).find(
          (rect) => rect.__data__.t === ts * 1000,
        ).__data__.v;
      const ranges = jest.spyOn(calendar, "getDomain");
      const records = {
        [day(1, 29, 12)]: 4,
        [day(2, 10, 1)]: 5,
        [day(2, 10, 23)]: 6,
        [day(2, 31, 23)]: -7,
        [day(12, 1)]: 8,
      };
      // A partial month update must leave the neighboring month intact.
      calendar.parseDatas(
        records,
        calendar.APPEND_ON_UPDATE,
        new window.Date(2024, domain === "month" ? 2 : 0, 1),
        new window.Date(2024, 3, 1),
      );
      expect(lookup(day(1, 29))).toBe(domain === "month" ? 2 : 6);
      expect(lookup(day(2, 10))).toBe(14);
      expect(lookup(day(2, 31))).toBe(-7);
      expect(ranges).not.toHaveBeenCalled();

      calendar.update({ [day(2, 10)]: 9 });
      expect(lookup(day(1, 29))).toBeNull();
      expect(lookup(day(2, 10))).toBe(9);
    },
  );

  it("sets initial bounds immediately and delegates events for unlabeled days", () => {
    const calendar = new window.CalHeatMap();
    const start = new window.Date(2024, 0, 1);
    const onClick = jest.fn();
    const time = +start / 1000;
    calendar.init({
      start,
      domain: "month",
      subDomain: "day",
      range: 1,
      displayLegend: false,
      tooltip: true,
      dayLabel: true,
      cellRadius: 5,
      onClick,
      data: { [time]: 4 },
    });
    const root = document.querySelector(".cal-heatmap-container");
    const graph = root.querySelector(".graph");
    expect(Number(root.getAttribute("width"))).toBeGreaterThan(0);
    expect(Number(root.getAttribute("height"))).toBeGreaterThan(0);
    expect(Number(graph.getAttribute("x"))).toBeGreaterThan(0);
    const group = graph.querySelector(".graph-subdomain-group");
    expect(group.childElementCount).toBe(31);
    const cell = group.firstElementChild;
    expect(cell.localName).toBe("rect");
    expect(cell.getAttribute("role")).toBe("img");
    expect(cell.getAttribute("rx")).toBe("5");
    expect(cell.__onclick).toBeUndefined();
    const send = (target, type) =>
      target.dispatchEvent(new window.MouseEvent(type, { bubbles: true }));
    send(group, "click");
    expect(onClick).not.toHaveBeenCalled();
    send(cell, "click");
    expect(onClick).toHaveBeenCalledWith(start, 4);
    calendar.update({ [time]: 7 });
    send(cell, "click");
    expect(onClick).toHaveBeenLastCalledWith(start, 7);
    send(cell, "mouseover");
    const tooltip = document.querySelector(".ch-tooltip");
    expect(tooltip.style.display).toBe("block");
    expect(tooltip.style.left).toMatch(/px$/);
    expect(tooltip.style.top).toMatch(/px$/);
    send(cell, "mouseout");
    expect(tooltip.style.display).toBe("none");
    calendar.next();
    const february = graph.querySelector(".m_2 .graph-subdomain-group");
    expect(february.childElementCount).toBe(29);
    send(february.firstElementChild, "click");
    expect(onClick).toHaveBeenLastCalledWith(new window.Date(2024, 1, 1), null);
  });

  it("reads consecutive UTC days across a leap day, gaps and navigation", () => {
    const day = (month, date) => Date.UTC(2024, month, date) / 1000;
    const heatmap = new window.ReviewHeatmap({
      domain: "month",
      subdomain: "day",
      range: 1,
      domLabForm: "%b",
      start: day(0, 1) * 1000,
      stop: day(6, 1) * 1000,
      today: day(2, 10) * 1000,
      offset: 0,
      legend: [1, 2, 3, 4],
      whole: true,
      cell_shape: "rectangle",
    });
    heatmap.create([
      [day(1, 28), 3, 4, 5],
      [day(2, 10), 0, 6],
      [day(2, 31), -7, -8],
    ]);
    const calendar = heatmap.heatmap;
    const count = (month, date) => {
      const time = new window.Date(2024, month, date).getTime();
      return [...document.querySelectorAll(".graph-rect")].find(
        (cell) => cell.__data__.t === time,
      ).__data__.v;
    };
    calendar.jumpTo(new window.Date(2024, 1, 1));
    expect(count(1, 29)).toBe(4);
    calendar.next();
    expect(count(2, 1)).toBe(5);
    expect(count(2, 2)).toBeNull();
    expect(count(2, 10)).toBe(0);
    expect(count(2, 11)).toBe(6);
    expect(count(2, 31)).toBe(-7);
    calendar.next();
    expect(count(3, 1)).toBe(-8);
    calendar.previous();
    expect(count(2, 1)).toBe(5);
  });

  it("converts timestamps near visible months and revisits them after navigation", () => {
    const day = (month, date) => Date.UTC(2024, month, date) / 1000;
    const options = {
      domain: "month",
      subdomain: "day",
      range: 1,
      domLabForm: "%b",
      start: day(1, 1) * 1000,
      stop: day(6, 1) * 1000,
      today: day(2, 10) * 1000,
      offset: 0,
      legend: [1, 2, 3, 4],
      whole: true,
      cell_shape: "rectangle",
    };
    const data = {
      [day(1, 29)]: 3,
      [day(2, 1)]: 4,
      [day(2, 10)]: 5,
      [day(2, 31) + 43200]: 6,
      [day(3, 1)]: -7,
      [day(6, 1)]: -8,
    };
    const heatmap = new window.ReviewHeatmap(options);
    heatmap.create(data);
    const calendar = heatmap.heatmap;
    calendar.jumpTo(new window.Date(2024, 2, 1));
    const convert = calendar.options.afterLoadData;
    const converted = convert(data);
    const local = (ts) =>
      ts + new window.Date(ts * 1000).getTimezoneOffset() * 60;
    expect(converted[local(day(2, 1))]).toBe(4);
    expect(converted[local(day(2, 10))]).toBe(5);
    expect(converted[local(day(2, 31) + 43200)]).toBe(6);
    expect(converted[local(day(6, 1))]).toBeUndefined();
    calendar.next();
    const april = document.querySelector(".m_4 .graph-rect");
    expect(april.__data__.v).toBe(-7);
  });

  it.each([true, false])(
    "paints data before the first frame and updates it with tooltip=%s",
    (tooltip) => {
      const calendar = new window.CalHeatMap();
      const start = new window.Date(2024, 0, 1);
      const timestamp = new window.Date(2024, 0, 15, 12).getTime() / 1000;
      calendar.init({
        start,
        domain: "month",
        subDomain: "day",
        range: 1,
        displayLegend: false,
        legend: [1, 5],
        tooltip,
        subDomainTextFormat: tooltip ? null : (_, count) => count,
        data: { [timestamp]: 4 },
      });

      const cell = document.querySelector(".graph-rect.q2");
      expect(cell).not.toBeNull();
      const group = cell.parentNode;
      if (tooltip) {
        expect(group.querySelector("title, text")).toBeNull();
      } else {
        expect(group.querySelector("title").textContent).toContain("4");
        expect(group.querySelector("text").textContent).toBe("4");
      }

      calendar.update({ [timestamp]: 8 });
      const clock = jest
        .spyOn(window.Date, "now")
        .mockReturnValue(Date.now() + 1000);
      try {
        window.d3.timer.flush();
      } finally {
        clock.mockRestore();
      }
      expect(cell.classList.contains("q3")).toBe(true);
    },
  );

  it("should render formatted bold tags as HTML rather than raw text", () => {
    // 2023-01-15 12:00:00 UTC (1673784000 seconds)
    const today = new Date(Date.UTC(2023, 0, 15, 12, 0, 0));
    const start = new Date(Date.UTC(2023, 0, 1, 0, 0, 0));
    const stop = new Date(Date.UTC(2023, 0, 31, 23, 59, 59));

    const options = {
      domain: "month",
      subdomain: "day",
      range: 1,
      domLabForm: "%b",
      start: start.getTime(),
      stop: stop.getTime(),
      today: today.getTime(),
      offset: 0,
      legend: [1, 2, 3, 4],
      whole: true,
      cell_shape: "rectangle",
    };

    const reviewHeatmap = new window.ReviewHeatmap(options);

    // We add 5 reviews on 2023-01-15
    const activeTimestamp = Math.floor(today.getTime() / 1000);
    const data = {
      [activeTimestamp]: 5,
    };

    reviewHeatmap.create(data);

    // Find the subdomain cells (usually <rect class="graph-rect ..."> or similar)
    const rects = document.querySelectorAll(".graph-rect");
    expect(rects.length).toBeGreaterThan(0);

    // Get the first rect and dispatch mouseover
    const cell = rects[0];
    const mouseOverEvent = new window.MouseEvent("mouseover", {
      bubbles: true,
      cancelable: true,
    });
    cell.dispatchEvent(mouseOverEvent);

    // Find the tooltip element
    const tooltip = document.querySelector(".ch-tooltip");
    expect(tooltip).not.toBeNull();

    // Verify it is displayed
    expect(tooltip.style.display).not.toBe("none");

    // The tooltip should parse the <b> tags, meaning we should find actual <b> elements
    const boldElements = tooltip.querySelectorAll("b");
    expect(boldElements.length).toBeGreaterThan(0);
    expect(tooltip.innerHTML).toContain("<b>");
  });
});
