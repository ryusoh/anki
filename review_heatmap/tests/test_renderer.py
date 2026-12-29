from __future__ import annotations

import copy
import json

from review_heatmap.renderer import HeatmapView


def test_return_to_deck_list_reuses_unchanged_reports(heatmap):
    render = heatmap.renderer.render
    whole = render(HeatmapView.deckbrowser)
    deck = render(HeatmapView.overview, current_deck_only=True)
    heatmap.db.queries.clear()
    assert render(HeatmapView.deckbrowser) == whole
    assert render(HeatmapView.overview, current_deck_only=True) == deck
    assert not heatmap.db.queries


def test_refresh_after_review_without_undo_step(heatmap):
    render = heatmap.renderer.render
    before = render(HeatmapView.deckbrowser)
    heatmap.db.conn.execute("INSERT INTO revlog VALUES (1700000000002, 1, 3)")
    assert render(HeatmapView.deckbrowser) != before


def test_change_deck_appearance_limits_and_day(heatmap):
    render = heatmap.renderer.render
    col = heatmap.mw.col
    deck = render(HeatmapView.overview, current_deck_only=True)
    col.decks.selected_id = 20
    assert render(HeatmapView.overview, current_deck_only=True) != deck
    whole = render(HeatmapView.deckbrowser)
    heatmap.config["synced"]["colors"] = "ice"
    new_theme = render(HeatmapView.deckbrowser)
    assert whole != new_theme
    col.sched.today += 1
    tomorrow = render(HeatmapView.deckbrowser)
    assert tomorrow != new_theme
    assert render(HeatmapView.deckbrowser, limhist=1) != tomorrow


def test_reopening_collection_with_matching_counters_rebinds_reporter(heatmap):
    render = heatmap.renderer.render
    heatmap.db.conn.execute("UPDATE cards SET queue=queue WHERE id=1")
    before = render(HeatmapView.deckbrowser)
    other = copy.copy(heatmap.mw.col)
    other.db = type(heatmap.db)()
    try:
        other.db.conn.execute("DELETE FROM revlog WHERE cid=1")
        assert heatmap.db.conn.total_changes == other.db.conn.total_changes
        heatmap.mw.col = other
        assert render(HeatmapView.deckbrowser) != before
    finally:
        other.db.conn.close()


def test_render_groups_consecutive_days_without_filling_gaps(heatmap, monkeypatch):
    activity = {0: 2, 86400: 0, 259200: -1, 345600: -2, 4102444800: -3}
    report = heatmap.reporter.get_report()._replace(activity=activity)
    monkeypatch.setattr(heatmap.reporter, "get_report", lambda **kwargs: report)
    html = heatmap.renderer.render(HeatmapView.deckbrowser)
    payload = html.split("reviewHeatmap.create(")[1].split(");")[0]
    assert json.loads(payload) == [[0, 2, 0], [259200, -1, -2], [4102444800, -3]]
    assert len(payload) < len(json.dumps(activity))
