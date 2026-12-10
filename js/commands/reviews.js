/**
 * Reviews Chart - Review History
 * Displays past review counts as a stacked bar chart
 */

import { bindLegendToggle, isLabelHidden } from "#js/commands/legendToggle.js";
import {
  parseRangeSpec,
  formatRange,
  DEFAULT_RANGE,
} from "#js/utils/timeRange.js";

const Chart = window.Chart;

let reviewsChart = null;

export function destroyCharts() {
  if (reviewsChart) {
    reviewsChart.destroy();
    reviewsChart = null;
  }
}

/**
 * Index window [start, end) of entries with from <= date <= to.
 * Entries are sorted ascending by date; linear scan is fine (~2.3k entries).
 */
function calendarSliceBounds(entries, spec) {
  let start = 0;
  if (spec.from !== null) {
    while (start < entries.length && entries[start].date < spec.from) start++;
  }
  let end = start;
  if (spec.to === null) {
    end = entries.length;
  } else {
    while (end < entries.length && entries[end].date <= spec.to) end++;
  }
  return { start, end };
}

/**
 * Resolve a range token into an index window [start, end) over
 * date-sorted entries. Shared by the global and by-deck branches below.
 */
function resolveSliceWindow(entries, rangeKey) {
  const spec = parseRangeSpec(rangeKey);
  if (!spec || spec.kind === "all") {
    return { start: 0, end: entries.length };
  }
  if (spec.kind === "duration") {
    return {
      start: Math.max(0, entries.length - spec.days),
      end: entries.length,
    };
  }
  return calendarSliceBounds(entries, spec);
}

function getByDeckReviewStats(payload, rangeKey) {
  const byDeckData = payload.reviewsByDeck || {};
  // Extract dates from global to ensure all dates are present
  const globalData = Array.isArray(payload.reviews) ? payload.reviews : [];
  const { start, end } = resolveSliceWindow(globalData, rangeKey);
  const globalSlice = globalData.slice(start, end);

  // Bolt: Use pre-allocated array instead of .map() to reduce garbage collection pressure.
  // This optimization bypasses callback function overhead during layout calculations.
  const targetDates = new Array(globalSlice.length);
  for (let i = 0, len = globalSlice.length; i < len; i++) {
    targetDates[i] = globalSlice[i].date;
  }
  const firstTargetDate = targetDates.length > 0 ? targetDates[0] : null;

  const preSliceGlobalTime = 0;

  // For each deck, construct an array matching targetDates
  const processedByDeck = {};
  const preSliceSumsByDeck = {};
  for (const [deckName, deckEntries] of Object.entries(byDeckData)) {
    const entryMap = new Map();
    let preSliceCount = 0;
    let preSliceTime = 0;
    deckEntries.forEach((entry) => {
      if (firstTargetDate && entry.date < firstTargetDate) {
        preSliceCount += entry.count || 0;
        preSliceTime += entry.time || 0;
      }
      entryMap.set(entry.date, entry);
    });
    preSliceSumsByDeck[deckName] = {
      count: preSliceCount,
      time: preSliceTime,
    };

    // Bolt: Use a pre-allocated array and a native for loop to initialize padded entries.
    // Doing this minimizes Date instantiations and object allocations compared to .map() chains.
    const paddedEntries = new Array(targetDates.length);
    for (let i = 0, len = targetDates.length; i < len; i++) {
      const date = targetDates[i];
      if (entryMap.has(date)) {
        paddedEntries[i] = entryMap.get(date);
      } else {
        // Empty entry
        paddedEntries[i] = {
          date: date,
          count: 0,
          time: 0,
          time_mature: 0,
          time_young: 0,
          time_learn: 0,
          time_relearn: 0,
          time_filtered: 0,
          mature: 0,
          young: 0,
          again: 0,
          hard: 0,
          good: 0,
          easy: 0,
          learn: 0,
          review: 0,
          relearn: 0,
          filtered: 0,
        };
      }
    }
    processedByDeck[deckName] = paddedEntries;
  }

  return {
    dates: targetDates,
    byDeck: processedByDeck,
    global: globalSlice,
    preSliceSumsByDeck,
    preSliceGlobalTime,
    allTimeByDeck: byDeckData,
  };
}

export function getReviewStatsData(rangeKey = DEFAULT_RANGE, byDeck = false) {
  const payload = window.reviewStatsData || {};

  if (byDeck) {
    return getByDeckReviewStats(payload, rangeKey);
  }

  const allData = Array.isArray(payload.reviews) ? payload.reviews : [];
  const { start: sliceIndex, end: sliceEnd } = resolveSliceWindow(
    allData,
    rangeKey,
  );
  const slice = allData.slice(sliceIndex, sliceEnd);

  const preSliceSum = {
    mature: 0,
    young: 0,
    learn: 0,
    relearn: 0,
    time_mature: 0,
    time_young: 0,
    time_learn: 0,
    time_relearn: 0,
    time: 0,
  };
  for (let i = 0; i < sliceIndex; i++) {
    preSliceSum.mature += allData[i].mature || 0;
    preSliceSum.young += allData[i].young || 0;
    preSliceSum.learn += allData[i].learn || 0;
    preSliceSum.relearn += allData[i].relearn || 0;
    preSliceSum.time_mature += allData[i].time_mature || 0;
    preSliceSum.time_young += allData[i].time_young || 0;
    preSliceSum.time_learn += allData[i].time_learn || 0;
    preSliceSum.time_relearn += allData[i].time_relearn || 0;
    preSliceSum.time += allData[i].time || 0;
  }
  slice.preSliceSum = preSliceSum;
  return slice;
}

const DECK_COLORS = [
  "hsla(216, 85%, 65%, 0.85)", // Azure Blue
  "hsla(348, 83%, 67%, 0.85)", // Neon Pink
  "hsla(152, 72%, 53%, 0.85)", // Emerald Green
  "hsla(268, 79%, 69%, 0.85)", // Amethyst Purple
  "hsla(32,  93%, 66%, 0.85)", // Tangerine
  "hsla(190, 90%, 55%, 0.85)", // Cyan
  "hsla(316, 73%, 62%, 0.85)", // Magenta
  "hsla(10,  85%, 66%, 0.85)", // Coral Red
  "hsla(230, 80%, 72%, 0.85)", // Periwinkle
  "hsla(118, 60%, 58%, 0.85)", // Mint Green
  "hsla(45,  95%, 60%, 0.85)", // Golden Yellow
  "hsla(175, 75%, 50%, 0.85)", // Turquoise
  "hsla(200, 80%, 75%, 0.85)", // Light Blue
  "hsla(330, 75%, 70%, 0.85)", // Rose
  "hsla(25,  90%, 65%, 0.85)", // Peach
];

export function getDeckColor(index) {
  return DECK_COLORS[index % DECK_COLORS.length];
}

export function groupAndSortDecks(byDeckData, showTime) {
  const groups = {};

  // Group by top-level deck name
  for (const [deckName, entries] of Object.entries(byDeckData)) {
    if (deckName === "Unknown") continue;

    // Bolt: Replace reduce with a for loop to eliminate O(N) callback allocations
    let total = 0;
    for (let i = 0; i < entries.length; i++) {
      const e = entries[i];
      total += showTime
        ? e.time || 0
        : (e.count || 0) + (e.mature || 0) + (e.young || 0);
    }

    const topLevelName = deckName.split("::")[0];
    if (!groups[topLevelName]) {
      groups[topLevelName] = {
        total: 0,
        subDecks: [],
      };
    }

    groups[topLevelName].total += total;
    groups[topLevelName].subDecks.push({
      deckName,
      total,
    });
  }

  // Sort groups by descending total
  const sortedGroups = Object.keys(groups).sort(
    (a, b) => groups[b].total - groups[a].total,
  );

  const result = [];
  let groupIndex = 0;

  for (const topLevel of sortedGroups) {
    const group = groups[topLevel];
    // Sort sub-decks within group by descending total
    group.subDecks.sort((a, b) => b.total - a.total);

    let subIndex = 0;
    for (const subDeck of group.subDecks) {
      result.push({
        deckName: subDeck.deckName,
        groupIndex,
        subIndex,
        totalInGroup: group.subDecks.length,
      });
      subIndex++;
    }
    groupIndex++;
  }

  return result;
}

export function getGroupedDeckColor(groupIndex, subIndex, totalInGroup) {
  const baseColor = DECK_COLORS[groupIndex % DECK_COLORS.length];

  if (totalInGroup <= 1 || subIndex === 0) return baseColor;

  // Expected format: "hsla(H, S%, L%, A)"
  const match = baseColor.match(
    /hsla\((\d+),\s*(\d+)%,\s*([\d.]+)%,\s*([\d.]+)\)/,
  );
  if (!match) return baseColor;

  let h = parseInt(match[1], 10);
  const s = parseInt(match[2], 10);
  let l = parseFloat(match[3]);
  const a = match[4];

  // Prime-number length offset arrays guarantee unique combinations
  // without cumulatively drifting into mathematical maximums (clamping).
  // Total unique combos within the family = 5 * 7 * 3 = 105 distinct colors.
  const hueOffsets = [0, 9, -9, 16, -16]; // Length 5
  const lightOffsets = [0, 18, -18, 10, -10, 26, -26]; // Length 7
  const satOffsets = [0, -25, -12]; // Length 3

  h = (h + hueOffsets[subIndex % hueOffsets.length] + 360) % 360;
  l = Math.max(
    25,
    Math.min(85, l + lightOffsets[subIndex % lightOffsets.length]),
  );

  const newS = Math.max(
    40,
    Math.min(100, s + satOffsets[subIndex % satOffsets.length]),
  );

  return `hsla(${Math.round(h)}, ${Math.round(newS)}%, ${Math.round(l)}%, ${a})`;
}

function hasReviewChartData(data, byDeck) {
  if (byDeck) {
    return data && data.dates && data.dates.length > 0;
  }
  return Array.isArray(data) && data.length > 0;
}

function buildByDeckLegendSpan(deckName, color, datasetIndex) {
  const span = document.createElement("span");
  span.setAttribute("data-dataset-index", datasetIndex.toString());
  const i = document.createElement("i");
  i.className = "legend-color";
  i.style.background = color;
  span.appendChild(i);
  span.appendChild(document.createTextNode(" " + deckName));
  return span;
}

const CATEGORY_STYLES = {
  Mature: { bg: "rgba(72, 199, 142, 0.85)", solid: "rgba(72, 199, 142, 1)" },
  Young: { bg: "rgba(73, 168, 236, 0.85)", solid: "rgba(73, 168, 236, 1)" },
  Relearn: { bg: "rgba(234, 67, 53, 0.85)", solid: "rgba(234, 67, 53, 1)" },
  Learn: { bg: "rgba(240, 185, 11, 0.85)", solid: "rgba(240, 185, 11, 1)" },
};

function buildCategoryDataset(
  name,
  seriesData,
  style,
  baselineParams,
  isCumulative,
) {
  return {
    label: name,
    hidden: isLabelHidden(name),
    data: seriesData,
    backgroundColor: style.bg,
    borderColor: isCumulative ? style.solid : "transparent",
    hoverBackgroundColor: style.bg,
    hoverBorderColor: isCumulative ? style.solid : "transparent",
    stack: "reviews",
    ...baselineParams,
  };
}

function buildGlobalLegend(legend) {
  if (!legend) return;
  legend.textContent = "";

  const categories = [
    { id: "0", name: "Mature", cls: "legend-color color-mature" },
    { id: "1", name: "Young", cls: "legend-color color-young" },
    { id: "2", name: "Relearn", cls: "legend-color color-relearn" },
    { id: "3", name: "Learn", cls: "legend-color color-learn" },
  ];

  for (const cat of categories) {
    const span = document.createElement("span");
    span.setAttribute("data-dataset-index", cat.id);
    const i = document.createElement("i");
    i.className = cat.cls;
    span.appendChild(i);
    span.appendChild(document.createTextNode(" " + cat.name));
    legend.appendChild(span);
  }

  legend.style.display = "flex";
  legend.style.flexWrap = "nowrap"; // reset
}

/**
 * Per-category value transform: hours when cumulative, minutes for
 * showTime, raw counts otherwise.
 */
function transformCategoryValue(timeValue, countValue, showTime, isCumulative) {
  if (showTime) {
    return isCumulative
      ? Number(((timeValue || 0) / 3600).toFixed(1))
      : Math.round((timeValue || 0) / 60);
  }
  return countValue || 0;
}

/**
 * Starting running sum for a category: the pre-slice contribution in the
 * active unit, or 0 for non-cumulative views.
 */
function initialSum(countValue, timeValue, showTime, isCumulative) {
  if (!isCumulative) return 0;
  return showTime ? Number((timeValue / 3600).toFixed(1)) : countValue;
}

function computeGlobalSeries(data, preSumObj, showTime, isCumulative) {
  // Bolt: Replace multiple array maps with a single loop to reduce O(N) array allocations and GC pressure
  const totalTimes = new Array(data.length);
  const matureData = new Array(data.length);
  const youngData = new Array(data.length);
  const learnData = new Array(data.length);
  const relearnData = new Array(data.length);

  let runSum = initialSum(0, preSumObj.time, true, isCumulative);
  let mSum = initialSum(
    preSumObj.mature,
    preSumObj.time_mature,
    showTime,
    isCumulative,
  );
  let ySum = initialSum(
    preSumObj.young,
    preSumObj.time_young,
    showTime,
    isCumulative,
  );
  let lSum = initialSum(
    preSumObj.learn,
    preSumObj.time_learn,
    showTime,
    isCumulative,
  );
  let rSum = initialSum(
    preSumObj.relearn,
    preSumObj.time_relearn,
    showTime,
    isCumulative,
  );

  for (let i = 0; i < data.length; i++) {
    const entry = data[i];

    let tTime = isCumulative
      ? Number((entry.time / 3600).toFixed(1))
      : Math.round(entry.time / 60);

    let tMature = transformCategoryValue(
      entry.time_mature,
      entry.mature,
      showTime,
      isCumulative,
    );
    let tYoung = transformCategoryValue(
      entry.time_young,
      entry.young,
      showTime,
      isCumulative,
    );
    let tLearn = transformCategoryValue(
      entry.time_learn,
      entry.learn,
      showTime,
      isCumulative,
    );
    let tRelearn = transformCategoryValue(
      entry.time_relearn,
      entry.relearn,
      showTime,
      isCumulative,
    );

    if (isCumulative) {
      runSum += tTime;
      tTime = Number(runSum.toFixed(1));

      mSum += tMature;
      ySum += tYoung;
      lSum += tLearn;
      rSum += tRelearn;

      tMature = Number(mSum.toFixed(1));
      tYoung = Number(ySum.toFixed(1));
      tLearn = Number(lSum.toFixed(1));
      tRelearn = Number(rSum.toFixed(1));
    }

    totalTimes[i] = tTime;
    matureData[i] = tMature;
    youngData[i] = tYoung;
    learnData[i] = tLearn;
    relearnData[i] = tRelearn;
  }

  return { totalTimes, matureData, youngData, learnData, relearnData };
}

function prepareGlobalChartData(data, showTime, isCumulative, legend) {
  // Normal mature/young/etc
  buildGlobalLegend(legend);

  // Bolt: Use pre-allocated array instead of .map() to reduce garbage collection pressure.
  const labels = new Array(data.length);
  for (let i = 0, len = data.length; i < len; i++) {
    labels[i] = data[i].date;
  }
  const isDense = labels.length > 100;
  const radius = isDense ? 0 : 4;
  const preSumObj = data.preSliceSum || {
    time: 0,
    mature: 0,
    young: 0,
    learn: 0,
    relearn: 0,
    time_mature: 0,
    time_young: 0,
    time_learn: 0,
    time_relearn: 0,
  };
  const series = computeGlobalSeries(data, preSumObj, showTime, isCumulative);

  const baselineParams = isCumulative
    ? {
        type: "line",
        fill: true,
        stepped: true,
        tension: 0,
        pointRadius: 0,
        pointHoverRadius: 4,
        borderWidth: 0,
      }
    : {
        type: "bar",
        borderRadius: radius,
        barPercentage: isDense ? 1.0 : 0.9,
        categoryPercentage: isDense ? 1.0 : 0.8,
        borderWidth: 0,
      };

  const datasets = [
    buildCategoryDataset(
      "Mature",
      series.matureData,
      CATEGORY_STYLES.Mature,
      baselineParams,
      isCumulative,
    ),
    buildCategoryDataset(
      "Young",
      series.youngData,
      CATEGORY_STYLES.Young,
      baselineParams,
      isCumulative,
    ),
    buildCategoryDataset(
      "Relearn",
      series.relearnData,
      CATEGORY_STYLES.Relearn,
      baselineParams,
      isCumulative,
    ),
    buildCategoryDataset(
      "Learn",
      series.learnData,
      CATEGORY_STYLES.Learn,
      baselineParams,
      isCumulative,
    ),
  ];

  return { labels, datasets, totalTimes: series.totalTimes };
}

function buildDeckDataset(
  deckInfo,
  data,
  showTime,
  isCumulative,
  radius,
  isDense,
) {
  const deckName = deckInfo.deckName;
  // Fetch padded slice data
  const deckEntries = data.byDeck[deckName];
  if (!deckEntries) return null;

  let preSum = 0;
  const deckPreSums =
    data.preSliceSumsByDeck && data.preSliceSumsByDeck[deckName]
      ? data.preSliceSumsByDeck[deckName]
      : { count: 0, time: 0 };

  // Bolt: Use pre-allocated array and single loop instead of chained maps
  const deckData = new Array(deckEntries.length);
  if (showTime) {
    preSum = isCumulative
      ? Number((deckPreSums.time / 3600).toFixed(1))
      : Math.round(deckPreSums.time / 60);
  } else {
    preSum = deckPreSums.count;
  }

  let runningSum = isCumulative ? preSum : 0;

  for (let i = 0; i < deckEntries.length; i++) {
    const e = deckEntries[i];
    let val;
    if (showTime) {
      val = isCumulative
        ? Number(((e.time || 0) / 3600).toFixed(1))
        : Math.round((e.time || 0) / 60);
    } else {
      val = e.count || 0;
    }

    if (isCumulative) {
      deckData[i] = Number((runningSum += val).toFixed(1));
    } else {
      deckData[i] = val;
    }
  }

  // Assign a related color dynamically based on group category
  const color = getGroupedDeckColor(
    deckInfo.groupIndex,
    deckInfo.subIndex,
    deckInfo.totalInGroup,
  );

  const datasetParams = isCumulative
    ? {
        type: "line",
        fill: true,
        stepped: true,
        tension: 0,
        pointRadius: 0,
        pointHoverRadius: 4,
        borderWidth: 0,
      }
    : {
        type: "bar",
        borderRadius: radius,
        barPercentage: isDense ? 1.0 : 0.9,
        categoryPercentage: isDense ? 1.0 : 0.8,
      };

  const resolvedBorderColor = isCumulative
    ? color.replace(/[\d.]+\)$/, "1)")
    : "transparent";

  return {
    dataset: {
      label: deckName,
      hidden: isLabelHidden(deckName),
      data: deckData,
      backgroundColor: color,
      borderColor: resolvedBorderColor,
      hoverBackgroundColor: color,
      hoverBorderColor: resolvedBorderColor,
      stack: "reviews",
      ...datasetParams,
    },
    color,
  };
}

function prepareByDeckChartData(data, showTime, isCumulative, legend) {
  const labels = data.dates;
  const isDense = labels.length > 100;
  const radius = isDense ? 0 : 4;
  // Bolt: Use pre-allocated array and single loop instead of chained maps
  const totalTimes = new Array(data.global.length);
  const datasets = [];
  let runSum = isCumulative
    ? data.preSliceGlobalTime
      ? Number((data.preSliceGlobalTime / 3600).toFixed(1))
      : 0
    : 0;

  for (let i = 0; i < data.global.length; i++) {
    const g = data.global[i];
    const val = isCumulative
      ? Number(((g.time || 0) / 3600).toFixed(1))
      : Math.round((g.time || 0) / 60);

    if (isCumulative) {
      totalTimes[i] = Number((runSum += val).toFixed(1));
    } else {
      totalTimes[i] = val;
    }
  }

  let datasetIndex = 0;
  const legendSpans = [];

  const groupedDecks = groupAndSortDecks(data.allTimeByDeck, showTime);

  for (const deckInfo of groupedDecks) {
    const built = buildDeckDataset(
      deckInfo,
      data,
      showTime,
      isCumulative,
      radius,
      isDense,
    );
    if (!built) continue;

    const { dataset, color } = built;
    datasets.push(dataset);
    legendSpans.push(
      buildByDeckLegendSpan(deckInfo.deckName, color, datasetIndex),
    );

    datasetIndex++;
  }

  if (legend) {
    legend.textContent = "";
    for (const span of legendSpans) {
      legend.appendChild(span);
    }
    legend.style.display = "flex";
    // Ensure wrap for many decks
    legend.style.flexWrap = "wrap";
    legend.style.rowGap = "8px";
  }

  return { labels, datasets, totalTimes };
}

export function renderReviewsChart(
  data,
  showTime = false,
  byDeck = false,
  isCumulative = false,
) {
  const canvas = document.getElementById("runningAmountCanvas");
  const section = document.getElementById("runningAmountSection");
  const legend = document.getElementById("chartLegend");

  if (!canvas || !section) {
    return { success: false, error: "Canvas or section not found" };
  }

  // Destroy existing chart
  if (reviewsChart) {
    reviewsChart.destroy();
    reviewsChart = null;
  }

  // Validate data presence
  if (!hasReviewChartData(data, byDeck)) {
    const empty = document.getElementById("runningAmountEmpty");
    if (empty) {
      empty.style.display = "block";
      empty.textContent = "No review data available.";
    }
    section.classList.remove("is-hidden");
    return { success: false, error: "No data" };
  }

  // Hide empty message
  const empty = document.getElementById("runningAmountEmpty");
  if (empty) empty.style.display = "none";

  const ctx = canvas.getContext("2d");

  const { labels, datasets, totalTimes } = byDeck
    ? prepareByDeckChartData(data, showTime, isCumulative, legend)
    : prepareGlobalChartData(data, showTime, isCumulative, legend);

  try {
    reviewsChart = new Chart(ctx, {
      data: {
        labels,
        datasets,
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: {
            stacked: true,
            ticks: {
              color: "#a9b4d0",
              font: { family: "JetBrains Mono, monospace", size: 9 },
              maxRotation: 45,
              minRotation: 45,
            },
            grid: { display: false },
          },
          y: {
            stacked: true,
            type: "linear",
            display: true,
            position: "left",
            ticks: {
              color: "#a9b4d0",
              precision: 0,
              font: { family: "JetBrains Mono, monospace", size: 10 },
            },
            grid: { color: "rgba(255,255,255,0.1)" },
            title: {
              display: true,
              text: showTime
                ? isCumulative
                  ? "Cumulative Time (hours)"
                  : "Time (minutes)"
                : isCumulative
                  ? "Cumulative Reviews"
                  : "Reviews",
              color: "#a9b4d0",
              font: { family: "JetBrains Mono, monospace", size: 10 },
            },
          },
        },
        plugins: {
          legend: { display: false },
          colors: false,
          tooltip: {
            backgroundColor: "rgba(2, 6, 20, 0.9)",
            titleFont: { family: "JetBrains Mono, monospace", size: 12 },
            bodyFont: { family: "JetBrains Mono, monospace", size: 11 },
            callbacks: {
              title: (items) => {
                let title = "";
                for (let i = 0; i < items.length; i++) {
                  title += (i > 0 ? "\n" : "") + items[i].label;
                }
                return title;
              },
              label: (ctx) => {
                const unit = isCumulative ? "h" : "min";
                if (showTime) {
                  return `${ctx.dataset.label}: ${ctx.raw} ${unit}`;
                } else {
                  const time = totalTimes[ctx.dataIndex];
                  return `${ctx.dataset.label}: ${ctx.raw} (${time} ${unit} total)`;
                }
              },
            },
          },
        },
      },
    });
  } catch (error) {
    console.error("Failed to render reviews chart:", error);
    const empty = document.getElementById("runningAmountEmpty");
    if (empty) {
      empty.style.display = "block";
      empty.textContent = "Chart rendering failed: " + error.message;
    }
    section.classList.remove("is-hidden");
    return { success: false, error: error.message };
  }

  section.classList.remove("is-hidden");

  // Wire click-to-toggle on bottom legend
  if (legend && reviewsChart) {
    bindLegendToggle(reviewsChart, legend);
  }

  return { success: true };
}

export function showReviews(
  rangeKey = DEFAULT_RANGE,
  showTime = false,
  byDeck = false,
  isCumulative = false,
) {
  // Check if data is loaded
  if (
    !window.reviewStatsData ||
    !Array.isArray(window.reviewStatsData.reviews)
  ) {
    return "Review stats not loaded yet. Please wait a moment and try again.";
  }

  const data = getReviewStatsData(rangeKey, byDeck);
  const rangeLabel = rangeKey || DEFAULT_RANGE;
  const rangeText = formatRange(rangeLabel);

  const result = renderReviewsChart(data, showTime, byDeck, isCumulative);
  if (result.success) {
    let modeText = showTime ? "time " : "";
    if (byDeck) modeText += "by deck ";
    if (isCumulative) modeText = "cumulative " + modeText;
    return `Rendered review ${modeText}history chart (${rangeText}).`;
  }
  return result.error;
}

export function getReviewsHelp() {
  return [
    "reviews [range]           - Render review history chart (stacked bar chart)",
    "reviews time [range]      - Render review time history chart",
    "reviews deck [range]      - Render review history chart broken down by deck",
    "reviews time deck [range] - Render review time history broken down by deck",
    "retention [range]         - Render retention rate chart (line chart)",
    "",
    "Modifiers:",
    "  cumulative (c)          - Toggle cumulative view for any review chart",
    "",
    "Ranges: 1m, 2m, 3m, 6m, 1y, 2y, 3y, 5y, 10y, all",
    "",
    "Examples:",
    "  reviews                 - Default: 1 month",
    "  reviews deck 6m         - 6 months, broken down by deck",
    "  reviews time 1y         - 1 year of time history",
    "  reviews time cumulative - Cumulative review time history",
    "  reviews all             - Full history",
    "  retention               - Default: 1 month",
    "  retention 1y            - 1 year retention trend",
    "",
    "Review chart shows stacked bars by card status:",
    "  🟢 Mature   - Cards with interval ≥ 21 days",
    "  🔵 Young    - Cards with interval < 21 days",
    "  🟡 Learn    - Cards in learning phase",
    "  🔴 Relearn  - Cards being relearned",
    "",
    "Plot subcommands:",
    "  plot due [range]               - Due forecast",
    "  plot reviews [range]           - Review history by maturity",
    "  plot reviews time [range]      - Review time track by maturity",
    "  plot reviews deck [range]      - Review history by deck",
    "  plot reviews time deck [range] - Review time track by deck",
    "  plot \u003Cchart\u003E cumulative [range] - Cumulative version of review charts",
    "  plot retention [range]         - Retention rate",
  ];
}
