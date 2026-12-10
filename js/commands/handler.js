/**
 * Terminal Command Handler
 * Routes commands to appropriate handlers and manages chart state
 * Uses trie for command validation and autocomplete
 */

import { createCommandTrie } from "../utils/trie.js";
import {
  parseRange,
  isValidRange,
  DEFAULT_RANGE,
  RANGE_HELP,
} from "../utils/timeRange.js";
import { showDue, destroyChart as destroyDueChart } from "./due.js";
import { showReviews, destroyCharts } from "./reviews.js";
import { showRetention, destroyRetentionChart } from "./retention.js";
import { toggleZoom, getZoomState } from "./zoom.js";

// Create command trie for validation
const commandTrie = createCommandTrie();

export { parseRange, isValidRange, DEFAULT_RANGE, RANGE_HELP };

/**
 * Terminal output sink: appends a styled line to the terminal.
 * @typedef {(text: string, className?: string) => void} AppendLine
 */

/** @type {string | null} */
let currentChart = null;
let activeTimeRange = DEFAULT_RANGE;

/**
 * Validate command against trie
 * @param {string} command - Command to validate
 * @returns {{valid: boolean, error?: string, suggestions?: string[], isPartial?: boolean}}
 */
export function validateCommand(command) {
  return commandTrie.validate(command);
}

/**
 * Get autocomplete suggestions
 * @param {string} prefix - Current input prefix
 * @param {number} limit - Max suggestions
 * @returns {string[]} - Suggestions
 */
export function getAutocomplete(prefix, limit = 5) {
  return commandTrie.autocomplete(prefix, limit);
}

/**
 * Get all registered commands
 * @returns {string[]} - All commands
 */
export function getAllCommands() {
  return commandTrie.getAllCommands();
}

export function clearCurrentChart() {
  // Destroy any existing chart instances (due, reviews, retention)
  destroyDueChart();
  destroyCharts();
  destroyRetentionChart();

  // Auto-unzoom if zoomed
  if (getZoomState()) {
    toggleZoom();
  }

  const section = document.getElementById("runningAmountSection");
  const legend = document.getElementById("chartLegend");

  if (section) {
    section.classList.add("is-hidden");
  }

  if (legend) {
    legend.textContent = "";
    legend.style.display = "none";
  }

  currentChart = null;
}

/**
 * @param {"due" | "reviews" | "retention"} chartType
 * @param {boolean} isTime
 * @param {boolean} isDeck
 * @param {boolean} isCumulative
 * @param {AppendLine} appendLine
 * @param {string} [rangeOverride]
 * @returns {{handled: boolean, command: string, range: string}}
 */
function updateChartState(
  chartType,
  isTime,
  isDeck,
  isCumulative,
  appendLine,
  rangeOverride,
) {
  clearCurrentChart();
  const range = rangeOverride || activeTimeRange;

  if (chartType === "reviews") {
    const message = showReviews(range, isTime, isDeck, isCumulative);
    appendLine(message, "success");

    let newChart = "reviews";
    if (isTime) newChart += "-time";
    if (isDeck) newChart += "-deck";
    if (isCumulative) newChart += "-cumulative";

    currentChart = newChart;
    activeTimeRange = range;
    return { handled: true, command: newChart, range };
  } else if (chartType === "due") {
    const message = showDue(range, isDeck);
    appendLine(message, "success");
    currentChart = isDeck ? "due-deck" : "due";
    activeTimeRange = range;
    return { handled: true, command: currentChart, range };
  } else {
    const message = showRetention(range);
    appendLine(message, "success");
    currentChart = "retention";
    activeTimeRange = range;
    return { handled: true, command: "retention", range };
  }
}

/**
 * @param {string} normalized
 * @param {AppendLine} appendLine
 */
function handleTimeRangeShortcut(normalized, appendLine) {
  // Auto-unzoom if zoomed
  if (getZoomState()) {
    toggleZoom();
  }
  // Apply shortcut to current chart (don't switch)
  activeTimeRange = normalized;

  if (currentChart && currentChart.startsWith("reviews")) {
    const isCumulative = currentChart.endsWith("-cumulative");
    const isTime = currentChart.includes("time");
    const isDeck = currentChart.includes("deck");
    return updateChartState(
      "reviews",
      isTime,
      isDeck,
      isCumulative,
      appendLine,
      normalized,
    );
  } else if (currentChart === "retention") {
    return updateChartState(
      "retention",
      false,
      false,
      false,
      appendLine,
      normalized,
    );
  } else if (currentChart === "due-deck") {
    return updateChartState("due", false, true, false, appendLine, normalized);
  } else {
    // Default to due chart
    return updateChartState("due", false, false, false, appendLine, normalized);
  }
}

/**
 * Plot/switch shortcut table. `due` entries only carry `deck`; `reviews`
 * entries carry the full flag set, so the union discriminates on `chart`.
 * @typedef {{chart: "due", deck: boolean}} DueShortcut
 * @typedef {{chart: "reviews", time: boolean, deck: boolean, cum: boolean}} ReviewsShortcut
 */

// Plot shortcuts mapping
/** @type {Object<string, DueShortcut | ReviewsShortcut>} */
const PLOT_SHORTCUTS = {
  pd: { chart: "due", deck: false },
  pr: { chart: "reviews", time: false, deck: false, cum: false },
  prd: { chart: "reviews", time: false, deck: true, cum: false },
  prt: { chart: "reviews", time: true, deck: false, cum: false },
  prtd: { chart: "reviews", time: true, deck: true, cum: false },
  prc: { chart: "reviews", time: false, deck: false, cum: true },
  prdc: { chart: "reviews", time: false, deck: true, cum: true },
  prtc: { chart: "reviews", time: true, deck: false, cum: true },
  prtdc: { chart: "reviews", time: true, deck: true, cum: true },
  prdtc: { chart: "reviews", time: true, deck: true, cum: true },
};

// Switch shortcuts
/** @type {Object<string, DueShortcut | ReviewsShortcut>} */
const SWITCH_SHORTCUTS = {
  d: { chart: "due", deck: false },
  dd: { chart: "due", deck: true },
  r: { chart: "reviews", time: false, deck: false, cum: false },
  rd: { chart: "reviews", time: false, deck: true, cum: false },
  rc: { chart: "reviews", time: false, deck: false, cum: true },
  rdc: { chart: "reviews", time: false, deck: true, cum: true },
  rtc: { chart: "reviews", time: true, deck: false, cum: true },
  rtdc: { chart: "reviews", time: true, deck: true, cum: true },
  rdtc: { chart: "reviews", time: true, deck: true, cum: true },
  rtd: { chart: "reviews", time: true, deck: true, cum: false },
};

/**
 * @param {string} normalized
 * @param {AppendLine} appendLine
 */
function applyPlotShortcut(normalized, appendLine) {
  const s = PLOT_SHORTCUTS[normalized];
  if (!s) return null;
  if (s.chart === "due") {
    return updateChartState("due", false, s.deck, false, appendLine);
  }
  let cmd = "plot-reviews";
  if (s.time) cmd += "-time";
  if (s.deck) cmd += "-deck";
  if (s.cum) cmd += "-cumulative";
  const res = updateChartState("reviews", s.time, s.deck, s.cum, appendLine);
  res.command = cmd; // override command name for tests
  return res;
}

/**
 * @param {string} normalized
 * @param {AppendLine} appendLine
 */
function applySwitchShortcut(normalized, appendLine) {
  const s = SWITCH_SHORTCUTS[normalized];
  if (!s) return null;
  if (s.chart === "due") {
    return updateChartState("due", false, s.deck, false, appendLine);
  }
  return updateChartState("reviews", s.time, s.deck, s.cum, appendLine);
}

function currentReviewsFlags() {
  const chart = /** @type {string} */ (currentChart);
  return {
    isCumulative: chart.endsWith("-cumulative"),
    isTime: chart.includes("time"),
    isDeck: chart.includes("deck"),
  };
}

/**
 * @param {AppendLine} appendLine
 */
function handleDeckToggle(appendLine) {
  if (currentChart && currentChart.startsWith("reviews")) {
    const flags = currentReviewsFlags();
    flags.isDeck = !flags.isDeck;
    return updateChartState(
      "reviews",
      flags.isTime,
      flags.isDeck,
      flags.isCumulative,
      appendLine,
    );
  } else if (currentChart === "due") {
    return updateChartState("due", false, true, false, appendLine);
  } else if (currentChart === "due-deck") {
    return updateChartState("due", false, false, false, appendLine);
  }
  return updateChartState("reviews", false, true, false, appendLine);
}

/**
 * @param {string} normalized
 * @param {AppendLine} appendLine
 */
function handleAbbreviations(normalized, appendLine) {
  if (normalized === "h" || normalized === "?") {
    showHelp(appendLine);
    return { handled: true, command: "help" };
  }
  if (normalized === "p" || normalized === "plot") {
    appendLine(
      "Usage: plot <due|reviews|reviews time|retention> [range]",
      "muted",
    );
    appendLine("Subcommands:", "muted");
    appendLine(
      "  plot due [range]               - Due forecast chart",
      "muted",
    );
    appendLine(
      "  plot reviews [range]           - Review history chart",
      "muted",
    );
    appendLine(
      "  plot reviews deck [range]      - Review history by deck",
      "muted",
    );
    appendLine(
      "  plot reviews time [range]      - Review time history chart",
      "muted",
    );
    appendLine(
      "  plot reviews time deck [range] - Review time history by deck",
      "muted",
    );
    appendLine(
      "  plot retention [range]         - Retention rate chart",
      "muted",
    );
    appendLine("Examples: pd, pd 3m, pr, pr 1y, prt 1y, prd 1m", "muted");
    return { handled: true, command: "plot" };
  }

  const plotRes = applyPlotShortcut(normalized, appendLine);
  if (plotRes) return plotRes;

  const switchRes = applySwitchShortcut(normalized, appendLine);
  if (switchRes) return switchRes;

  // Toggles
  if (normalized === "c" || normalized === "cumulative") {
    if (currentChart && currentChart.startsWith("reviews")) {
      const flags = currentReviewsFlags();
      flags.isCumulative = !flags.isCumulative;
      return updateChartState(
        "reviews",
        flags.isTime,
        flags.isDeck,
        flags.isCumulative,
        appendLine,
      );
    }
    return updateChartState("reviews", false, false, true, appendLine);
  }

  if (normalized === "rt" || normalized === "t" || normalized === "time") {
    if (currentChart && currentChart.startsWith("reviews")) {
      const flags = currentReviewsFlags();
      flags.isTime = !flags.isTime;
      return updateChartState(
        "reviews",
        flags.isTime,
        flags.isDeck,
        flags.isCumulative,
        appendLine,
      );
    }
    return updateChartState("reviews", true, false, false, appendLine);
  }

  if (normalized === "deck" || normalized === "dk") {
    return handleDeckToggle(appendLine);
  }

  return null;
}

/**
 * @param {string} normalized
 * @param {string} activeTimeRange
 * @param {AppendLine} appendLine
 */
function handlePlotCommand(normalized, activeTimeRange, appendLine) {
  const plotMatch = normalized.match(
    /^plot\s+(due\s+deck|due|reviews\s+time\s+deck\s+cumulative|reviews\s+deck\s+time\s+cumulative|reviews\s+deck\s+cumulative|reviews\s+time\s+cumulative|reviews\s+cumulative|reviews\s+time\s+deck|reviews\s+deck\s+time|reviews\s+deck|reviews\s+time|reviews|retention)\s*(.*)$/,
  );
  if (plotMatch) {
    let [, chartType, rangeStr] = plotMatch;
    // Normalize chartType spaces to single space for easier comparison
    chartType = chartType.replace(/\s+/g, " ");
    const range = rangeStr.trim() || activeTimeRange;

    if (range && !isValidRange(range)) {
      appendLine(`Unknown range: ${range}`, "warn");
      appendLine(RANGE_HELP, "muted");
      return { handled: true, command: "plot", error: "invalid range" };
    }

    if (chartType === "due") {
      const res = updateChartState(
        "due",
        false,
        false,
        false,
        appendLine,
        range,
      );
      res.command = "plot-due";
      return res;
    } else if (chartType === "due deck") {
      const res = updateChartState(
        "due",
        false,
        true,
        false,
        appendLine,
        range,
      );
      res.command = "plot-due-deck";
      return res;
    } else if (chartType === "reviews time") {
      const res = updateChartState(
        "reviews",
        true,
        false,
        false,
        appendLine,
        range,
      );
      res.command = "plot-reviews-time";
      return res;
    } else if (chartType === "reviews") {
      const res = updateChartState(
        "reviews",
        false,
        false,
        false,
        appendLine,
        range,
      );
      res.command = "plot-reviews";
      return res;
    } else if (
      chartType === "reviews time deck" ||
      chartType === "reviews deck time"
    ) {
      const res = updateChartState(
        "reviews",
        true,
        true,
        false,
        appendLine,
        range,
      );
      res.command = "plot-reviews-time-deck";
      return res;
    } else if (chartType === "reviews deck") {
      const res = updateChartState(
        "reviews",
        false,
        true,
        false,
        appendLine,
        range,
      );
      res.command = "plot-reviews-deck";
      return res;
    } else if (chartType === "reviews time cumulative") {
      const res = updateChartState(
        "reviews",
        true,
        false,
        true,
        appendLine,
        range,
      );
      res.command = "plot-reviews-time-cumulative";
      return res;
    } else if (chartType === "reviews cumulative") {
      const res = updateChartState(
        "reviews",
        false,
        false,
        true,
        appendLine,
        range,
      );
      res.command = "plot-reviews-cumulative";
      return res;
    } else if (
      chartType === "reviews time deck cumulative" ||
      chartType === "reviews deck time cumulative"
    ) {
      const res = updateChartState(
        "reviews",
        true,
        true,
        true,
        appendLine,
        range,
      );
      res.command = "plot-reviews-time-deck-cumulative";
      return res;
    } else if (chartType === "reviews deck cumulative") {
      const res = updateChartState(
        "reviews",
        false,
        true,
        true,
        appendLine,
        range,
      );
      res.command = "plot-reviews-deck-cumulative";
      return res;
    } else {
      const res = updateChartState(
        "retention",
        false,
        false,
        false,
        appendLine,
        range,
      );
      res.command = "plot-retention";
      return res;
    }
  }
  return null;
}

/**
 * @typedef {Object} RangeCommandSpec
 * @property {RegExp} re
 * @property {number} rangeGroup - capture group holding the optional range
 * @property {string} name
 * @property {"due" | "reviews" | "retention"} chart
 * @property {[boolean, boolean, boolean]} flags - [isTime, isDeck, isCumulative]
 * @property {string[]} [skipIfIncludes]
 * @property {string[]} [skipIfStartsWith]
 */

// `<chart> [modifier...] [range]` commands, tried in order. `flags` are the
// [isTime, isDeck, isCumulative] arguments to updateChartState; a spec whose
// guard matches nothing is skipped so a later spec (or the `show` handler)
// can take it.
/** @type {RangeCommandSpec[]} */
const RANGE_COMMAND_SPECS = [
  {
    re: /^due\s+deck(?:\s+(.+))?$/,
    rangeGroup: 1,
    name: "due-deck",
    chart: "due",
    flags: [false, true, false],
  },
  {
    re: /^(due|future)(?:\s+(.+))?$/,
    rangeGroup: 2,
    name: "due",
    chart: "due",
    flags: [false, false, false],
    skipIfIncludes: ["deck"],
  },
  {
    re: /^reviews\s+(time\s+deck|deck\s+time)\s+cumulative(?:\s+(.+))?$/,
    rangeGroup: 2,
    name: "reviews-time-deck-cumulative",
    chart: "reviews",
    flags: [true, true, true],
  },
  {
    re: /^reviews\s+time\s+cumulative(?:\s+(.+))?$/,
    rangeGroup: 1,
    name: "reviews-time-cumulative",
    chart: "reviews",
    flags: [true, false, true],
    skipIfIncludes: ["deck"],
  },
  {
    re: /^reviews\s+deck\s+cumulative(?:\s+(.+))?$/,
    rangeGroup: 1,
    name: "reviews-deck-cumulative",
    chart: "reviews",
    flags: [false, true, true],
    skipIfIncludes: ["time"],
  },
  {
    re: /^reviews\s+cumulative(?:\s+(.+))?$/,
    rangeGroup: 1,
    name: "reviews-cumulative",
    chart: "reviews",
    flags: [false, false, true],
    skipIfIncludes: ["time", "deck"],
    skipIfStartsWith: ["show"],
  },
  {
    re: /^reviews\s+(time\s+deck|deck\s+time)(?:\s+(.+))?$/,
    rangeGroup: 2,
    name: "reviews-time-deck",
    chart: "reviews",
    flags: [true, true, false],
    skipIfIncludes: ["cumulative"],
  },
  {
    re: /^reviews\s+time(?:\s+(.+))?$/,
    rangeGroup: 1,
    name: "reviews-time",
    chart: "reviews",
    flags: [true, false, false],
    skipIfIncludes: ["deck", "cumulative"],
  },
  {
    re: /^reviews\s+deck(?:\s+(.+))?$/,
    rangeGroup: 1,
    name: "reviews-deck",
    chart: "reviews",
    flags: [false, true, false],
    skipIfIncludes: ["time", "cumulative"],
  },
  {
    re: /^reviews(?:\s+(.+))?$/,
    rangeGroup: 1,
    name: "reviews",
    chart: "reviews",
    flags: [false, false, false],
    skipIfIncludes: ["time", "deck", "cumulative"],
    skipIfStartsWith: ["show"],
  },
  {
    re: /^retention(?:\s+(.+))?$/,
    rangeGroup: 1,
    name: "retention",
    chart: "retention",
    flags: [false, false, false],
    skipIfStartsWith: ["show"],
  },
];

/**
 * @param {RangeCommandSpec} spec
 * @param {string} normalized
 * @param {string} activeTimeRange
 * @param {AppendLine} appendLine
 */
function handleRangeSpec(spec, normalized, activeTimeRange, appendLine) {
  const m = normalized.match(spec.re);
  if (!m) return null;
  if (
    spec.skipIfIncludes &&
    spec.skipIfIncludes.some((word) => normalized.includes(word))
  ) {
    return null;
  }
  if (
    spec.skipIfStartsWith &&
    spec.skipIfStartsWith.some((word) => normalized.startsWith(word))
  ) {
    return null;
  }
  const range = m[spec.rangeGroup] || activeTimeRange;
  if (isValidRange(range)) {
    return updateChartState(
      spec.chart,
      spec.flags[0],
      spec.flags[1],
      spec.flags[2],
      appendLine,
      range,
    );
  }
  if (m[spec.rangeGroup]) {
    appendLine(`Unknown range: ${m[spec.rangeGroup]}`, "warn");
    appendLine(RANGE_HELP, "muted");
    return { handled: true, command: spec.name, error: "invalid range" };
  }
  return null;
}

/**
 * @param {string} normalized
 * @param {string} activeTimeRange
 * @param {AppendLine} appendLine
 */
function handleRegexCommands(normalized, activeTimeRange, appendLine) {
  for (const spec of RANGE_COMMAND_SPECS) {
    const res = handleRangeSpec(spec, normalized, activeTimeRange, appendLine);
    if (res) return res;
  }

  // show due [range] / show reviews [range]
  if (normalized.startsWith("show ")) {
    const parts = normalized.split(/\s+/);
    if (parts[1] === "due" || parts[1] === "future") {
      const range = parts[2] || activeTimeRange;
      if (isValidRange(range)) {
        return updateChartState("due", false, false, false, appendLine, range);
      }
    } else if (parts[1] === "reviews") {
      const range = parts[2] || activeTimeRange;
      if (isValidRange(range)) {
        return updateChartState(
          "reviews",
          false,
          false,
          false,
          appendLine,
          range,
        );
      }
    }
    appendLine(`Unknown chart: ${parts[1]}`, "warn");
    return { handled: true, command: "show", error: "unknown chart" };
  }

  return null;
}

/**
 * @param {string} input
 * @param {AppendLine} appendLine
 */
export function handleCommand(input, appendLine) {
  const normalized = input.toLowerCase().trim();

  if (!normalized) {
    return { handled: false };
  }

  // Validate command against trie
  const validation = commandTrie.validate(normalized);

  // Check if it's a valid dynamic range shortcut (e.g. "1y5m")
  const isShortcut = isValidRange(normalized);

  const dynamicPatterns = [
    /^plot\s+(due|reviews\s+time\s+deck|reviews\s+deck\s+time|reviews\s+deck|reviews\s+time|reviews|retention)\s+(.+)$/,
    /^(due|future|reviews\s+time\s+deck|reviews\s+deck\s+time|reviews\s+deck|reviews\s+time|reviews|retention)\s+(.+)$/,
    /^show\s+(due|future|reviews|.*)\s*(.*)$/,
  ];
  const isDynamic = dynamicPatterns.some((re) => {
    const match = normalized.match(re);
    // Let dynamic pattern pass even if invalid range so we can handle invalid range error msg
    // The previous check was requiring a VALID range. We just need to know if the pattern matches.
    return match !== null;
  });

  // If command is not valid in trie, not a shortcut, and not dynamic, reject it
  if (!validation.valid && !validation.isPartial && !isShortcut && !isDynamic) {
    appendLine(`Unknown command: ${input}`, "error");
    if (validation.suggestions && validation.suggestions.length > 0) {
      appendLine(`Did you mean: ${validation.suggestions.join(", ")}`, "muted");
    } else {
      appendLine(`Type 'help' for available commands`, "muted");
    }
    return { handled: true, command: "unknown", error: "not in trie" };
  }

  // Handle zoom command
  if (normalized === "zoom" || normalized === "z") {
    toggleZoom().then((result) => {
      appendLine(result.message, "success");
    });
    return { handled: true, command: "zoom" };
  }

  // Handle time range shortcuts - apply to current chart
  if (isShortcut) {
    return handleTimeRangeShortcut(normalized, appendLine);
  }

  // Handle abbreviations (h, p, pr, d, etc.)
  const abbrRes = handleAbbreviations(normalized, appendLine);
  if (abbrRes) return abbrRes;

  // Handle plot command
  const plotRes = handlePlotCommand(normalized, activeTimeRange, appendLine);
  if (plotRes) return plotRes;

  // Handle regex/full commands
  const regexRes = handleRegexCommands(normalized, activeTimeRange, appendLine);
  if (regexRes) return regexRes;

  return { handled: false };
}

/**
 * @param {AppendLine} appendLine
 */
export function showHelp(appendLine) {
  appendLine("Available commands:", "muted");
  appendLine(" - help: show this message", "muted");
  appendLine(" - charts: list available charts", "muted");
  appendLine(" - plot due [range]: render upcoming reviews chart", "muted");
  appendLine(
    " - plot reviews [range]: render review history chart (append cumulative for running total)",
    "muted",
  );
  appendLine(
    " - plot reviews deck [range]: render review history chart broken down by deck",
    "muted",
  );
  appendLine(
    " - plot reviews time [range]: render review time history chart",
    "muted",
  );
  appendLine(
    " - plot reviews time deck [range]: render review time by deck chart",
    "muted",
  );
  appendLine(" - plot retention [range]: render retention rate chart", "muted");
  appendLine(" - zoom (z): toggle terminal zoom", "muted");
  appendLine(" - clear: clear terminal output", "muted");
  appendLine("", "muted");
  appendLine("Time ranges:", "muted");
  appendLine("  1m-12m, 1y+ (e.g. 13y), Nd (e.g. 15d)", "muted");
  appendLine("  Combos: 1y4m, 3m9d, 2y6m15d", "muted");
  appendLine("  2025, 2023q2 (calendar year / quarter)", "muted");
  appendLine("  2027:2028, f:2026, to:2028 (calendar spans)", "muted");
  appendLine("  all (full history)", "muted");
  appendLine("", "muted");
  appendLine("Examples:", "muted");
  appendLine("  plot due          - Default: 1 month", "muted");
  appendLine("  plot due 3m9d     - 3 months and 9 days", "muted");
  appendLine("  plot reviews 1y   - 1 year", "muted");
  appendLine("  plot reviews 2025 - Calendar year 2025", "muted");
  appendLine("  plot retention 1y4m - 1 year and 4 months", "muted");
  appendLine("", "muted");
  appendLine("Shortcuts (no 'plot' needed):", "muted");
  appendLine(
    "  due, reviews, time, cumulative - Show or toggle chart context",
    "muted",
  );
  appendLine(
    "  1m, 1y4m, all                  - Quick ranges for current chart",
    "muted",
  );
  appendLine("  z                              - Toggle zoom", "muted");
}

/**
 * @param {AppendLine} appendLine
 */
export function listCharts(appendLine) {
  appendLine("Charts available:", "muted");
  appendLine(" - plot due [range]: stacked mature vs. young cards", "muted");
  appendLine(
    " - plot reviews [range]: review history stacked by status",
    "muted",
  );
  appendLine(
    " - plot reviews time [range]: review time history stacked by status",
    "muted",
  );
  appendLine(" - plot retention [range]: retention rate line chart", "muted");
  appendLine("", "muted");
  appendLine("Time ranges:", "muted");
  appendLine("  1m-12m, 1y+, Nd, combos (1y4m, 3m9d), all", "muted");
  appendLine("  2025, 2023q2 (calendar year / quarter)", "muted");
  appendLine("  2027:2028, f:2026, to:2028 (calendar spans)", "muted");
  appendLine("", "muted");
  appendLine("Examples:", "muted");
  appendLine("  plot due            - Next 30 days (default)", "muted");
  appendLine("  plot due 3m9d       - Next 3 months and 9 days", "muted");
  appendLine("  plot reviews 1y     - Last 1 year history", "muted");
  appendLine("  plot reviews 2025   - Calendar year 2025", "muted");
  appendLine("  plot retention 1y4m - Last 1 year and 4 months", "muted");
  appendLine("", "muted");
  appendLine("Shortcuts:", "muted");
  appendLine(
    "  due, reviews, time, cumulative - Quick chart access and context modification",
    "muted",
  );
  appendLine(
    "  2m, 1y4m, all                  - Ranges for current chart",
    "muted",
  );
}

export function getCurrentChart() {
  return currentChart;
}
