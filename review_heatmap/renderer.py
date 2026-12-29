# -*- coding: utf-8 -*-

# Review Heatmap Add-on for Anki
#
# Copyright (C) 2016-2022  Aristotelis P. <https//glutanimate.com/>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version, with the additions
# listed at the end of the accompanied license file.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
# NOTE: This program is subject to certain additional terms pursuant to
# Section 7 of the GNU Affero General Public License.  You should have
# received a copy of these additional terms immediately following the
# terms and conditions of the GNU Affero General Public License which
# accompanied this program.
#
# If not, please request a copy through one of the means of contact
# listed here: <https://glutanimate.com/contact/>.
#
# Any modifications to this file must keep this entire header intact.

"""
Heatmap and stats elements generation
"""

from __future__ import annotations

import json
from enum import Enum
from typing import TYPE_CHECKING, Dict, List, NamedTuple, Optional, Tuple

from aqt.main import AnkiQt

from .activity import ActivityReport, ActivityReporter, StatsEntry, StatsType
from .config import heatmap_modes
from .libaddon.platform import PLATFORM
from .web_content import (
    CSS_DISABLE_HEATMAP,
    CSS_DISABLE_STATS,
    CSS_MODE_PREFIX,
    CSS_PLATFORM_PREFIX,
    CSS_SHAPE_PREFIX,
    CSS_THEME_PREFIX,
    CSS_VIEW_PREFIX,
    HTML_HEATMAP,
    HTML_INFO_NODATA,
    HTML_MAIN_ELEMENT,
    HTML_STREAK,
)

if TYPE_CHECKING:
    from .libaddon.anki.configmanager import ConfigManager


# workaround for list comprehensions not working in class-scope
def _compress_levels(colors, indices):
    return [colors[i] for i in indices]  # type: ignore


class HeatmapView(Enum):
    deckbrowser = 0
    overview = 1
    stats = 2


class _StatsVisual(NamedTuple):
    levels: Optional[List[Tuple[int, str]]]
    unit: Optional[str]


class _RenderCache(NamedTuple):
    html: str
    key: tuple
    report: Optional[ActivityReport]


class HeatmapRenderer:

    _css_colors: Tuple[str, str, str, str, str, str, str, str, str, str, str] = (
        "rh-col0",
        "rh-col11",
        "rh-col12",
        "rh-col13",
        "rh-col14",
        "rh-col15",
        "rh-col16",
        "rh-col17",
        "rh-col18",
        "rh-col19",
        "rh-col20",
    )

    _stats_formatting: Dict[StatsType, _StatsVisual] = {
        StatsType.streak: _StatsVisual(
            levels=list(
                zip(
                    (0, 14, 30, 90, 180, 365),
                    _compress_levels(_css_colors, (0, 2, 4, 6, 9, 10)),
                )
            ),
            unit="day",
        ),
        StatsType.percentage: _StatsVisual(
            levels=list(zip((0, 25, 50, 60, 70, 80, 85, 90, 95, 99), _css_colors)),
            unit=None,
        ),
        StatsType.cards: _StatsVisual(levels=None, unit="card"),
    }

    _dynamic_legend_factors: Tuple[float, ...] = (
        0.125,
        0.25,
        0.5,
        0.75,
        1.0,
        1.25,
        1.5,
        2.0,
        4.0,
    )

    def __init__(self, mw: AnkiQt, reporter: ActivityReporter, config: ConfigManager):
        self._mw: AnkiQt = mw
        self._config: ConfigManager = config
        self._reporter: ActivityReporter = reporter
        self._render_cache: dict[HeatmapView, _RenderCache] = {}

    def render(
        self,
        view: HeatmapView,
        limhist: Optional[int] = None,
        limfcst: Optional[int] = None,
        current_deck_only: bool = False,
    ) -> str:
        col = self._mw.col
        self._reporter.set_collection(col)
        prefs = self._config["profile"]
        # Selecting the current deck advances the undo step even without a write.
        # SQLite counts writes on this connection and commits from other connections.
        key = (
            col.db,
            col.db.first("SELECT total_changes(), data_version FROM pragma_data_version"),
            col.sched.today,
            self._reporter._today,
            self._reporter._offset,
            col.decks.current()["id"] if current_deck_only else None,
            limhist,
            limfcst,
            json.dumps(self._config["synced"]),
            prefs["display"][view.name],
            prefs["statsvis"],
        )
        cached = self._render_cache.get(view)
        if cached and cached.key == key:
            if not current_deck_only and cached.report:
                self._save_current_perf(cached.report)
            return cached.html

        report = self._reporter.get_report(
            limhist=limhist, limfcst=limfcst, current_deck_only=current_deck_only
        )
        if report is None:
            html = HTML_MAIN_ELEMENT.format(content=HTML_INFO_NODATA, classes="")
            self._render_cache[view] = _RenderCache(html, key, None)
            return html

        dynamic_legend = self._dynamic_legend(report.stats.activity_daily_avg.value)
        heatmap_legend = self._heatmap_legend(dynamic_legend)

        classes = self._get_css_classes(view)

        if prefs["display"][view.name]:
            heatmap = self._generate_heatmap_elm(report, heatmap_legend, current_deck_only)
        else:
            heatmap = ""
            classes.append(CSS_DISABLE_HEATMAP)

        if prefs["display"][view.name] or prefs["statsvis"]:
            stats = ""
            # classes.append(CSS_DISABLE_STATS)
        else:
            stats = ""
            classes.append(CSS_DISABLE_STATS)

        if not current_deck_only:
            self._save_current_perf(report)

        render = HTML_MAIN_ELEMENT.format(content=heatmap + stats, classes=" ".join(classes))

        self._render_cache[view] = _RenderCache(render, key, report)

        return render

    def set_activity_reporter(self, reporter: ActivityReporter):
        self.invalidate_cache()
        self._reporter = reporter

    def invalidate_cache(self):
        self._render_cache.clear()

    def _get_css_classes(self, view: HeatmapView) -> List[str]:
        conf = self._config["synced"]
        classes = [
            f"{CSS_PLATFORM_PREFIX}-{PLATFORM}",
            f"{CSS_THEME_PREFIX}-{conf['colors']}",
            f"{CSS_MODE_PREFIX}-{conf['mode']}",
            f"{CSS_SHAPE_PREFIX}-{conf.get('cell_shape', 'rectangle')}",
            f"{CSS_VIEW_PREFIX}-{view.name}",
        ]
        return classes

    def _generate_heatmap_elm(
        self, report: ActivityReport, dynamic_legend, current_deck_only: bool
    ) -> str:
        mode = heatmap_modes[self._config["synced"]["mode"]]
        cell_shape = self._config["synced"].get("cell_shape", "rectangle")

        options = {
            "domain": mode["domain"],
            "subdomain": mode["subDomain"],
            "range": mode["range"],
            "domLabForm": mode["domLabForm"],
            "start": report.start,
            "stop": report.stop,
            "today": report.today,
            "offset": report.offset,
            "legend": dynamic_legend,
            "whole": not current_deck_only,
            "cell_shape": cell_shape,
        }

        # Each run starts with one UTC timestamp followed by consecutive daily counts.
        runs: List[List[int]] = []
        next_day = None
        for timestamp, count in report.activity.items():
            if timestamp != next_day:
                runs.append([timestamp])
            runs[-1].append(count)
            next_day = timestamp + 86400

        return HTML_HEATMAP.format(
            options=json.dumps(options), data=json.dumps(runs, separators=(",", ":"))
        )

    def _generate_stats_elm(self, data: ActivityReport, dynamic_legend) -> str:
        dynamic_levels = self._get_dynamic_levels(dynamic_legend)
        stats_formatting = self._stats_formatting

        format_dict: Dict[str, str] = {}
        stats_entry: StatsEntry

        for name, stats_entry in data.stats._asdict().items():
            stat_format = stats_formatting[stats_entry.type]

            value = stats_entry.value
            levels = stat_format.levels

            if levels is None:
                levels = dynamic_levels

            css_class = self._css_colors[0]
            for threshold, cls in levels:
                css_class = cls
                if value <= threshold:
                    break

            unit = stat_format.unit
            label = self._maybe_pluralize(value, unit) if unit else str(value)

            format_dict["class_" + name] = css_class
            format_dict["text_" + name] = label

        return HTML_STREAK.format(**format_dict)

    def _get_dynamic_levels(self, dynamic_legend) -> List[Tuple[int, str]]:
        return list(zip(dynamic_legend, self._css_colors))

    def _heatmap_legend(self, legend: List[float]) -> List[float]:
        # Inverted negative legend for future dates. Allows us to
        # implement different color schemes for past and future without
        # having to modify cal-heatmap:
        return [-i for i in legend[::-1]] + [0.0] + legend

    def _stats_legend(self, legend: List[float]) -> List[float]:
        return [0.0] + legend

    def _dynamic_legend(self, average: int) -> List[float]:
        # set default average if average too low for informational levels
        avg = max(20, average)
        return [fct * avg for fct in self._dynamic_legend_factors]

    @staticmethod
    def _maybe_pluralize(count: float, term: str) -> str:
        return "{} {}{}".format(str(count), term, "s" if abs(count) > 1 else "")

    def _save_current_perf(self, activity_report: ActivityReport):
        """
        Store current performance in mw object

        Just a quick hack that allows us to assess user performance from
        other distant parts of the code / other add-ons
        """
        self._mw._hmStreakMax = activity_report.stats.streak_max.value  # type: ignore
        self._mw._hmStreakCur = activity_report.stats.streak_cur.value  # type: ignore
        self._mw._hmActivityDailyAvg = activity_report.stats.activity_daily_avg.value  # type: ignore
