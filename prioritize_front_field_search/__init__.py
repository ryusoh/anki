# Add-on initialization
from __future__ import annotations

import logging
import traceback

from .search import extract_terms, make_front_scorer, score_front_match

_CHUNK_SIZE = 900
_FIRST_FIELD_SQL = (
    "case when instr({col}, char(31)) > 0 then substr({col}, 1, instr({col}, char(31)) - 1) "
    "else {col} end"
)


def _all_models_front_at_zero(col) -> bool:
    """True when every notetype in the collection places 'Front' (or default) at ord 0."""
    models_mgr = getattr(col, "models", None)
    if models_mgr is None or not hasattr(models_mgr, "all"):
        return False
    models = models_mgr.all()
    if not isinstance(models, list) or not models:
        return False
    for model in models:
        if not isinstance(model, dict):
            return False
        for fld in model.get("flds", ()):
            if fld.get("name") == "Front":
                if fld.get("ord", 0) != 0:
                    return False
                break
    return True


def _fetch_first_fields_fast(col, all_sorted_ids, is_notes_mode):
    """Fetch only field 0 in SQL, avoiding transferring full note HTML bodies."""
    note_data = {}
    if is_notes_mode:
        expr = _FIRST_FIELD_SQL.format(col="flds")
        sql_tmpl = f"select id, {expr} from notes where id in ({{ids}})"
    else:
        expr = _FIRST_FIELD_SQL.format(col="n.flds")
        sql_tmpl = (
            f"select c.id, {expr} from cards c join notes n on c.nid = n.id "
            f"where c.id in ({{ids}})"
        )

    for i in range(0, len(all_sorted_ids), _CHUNK_SIZE):
        chunk = all_sorted_ids[i : i + _CHUNK_SIZE]
        id_list = ",".join(str(int(item_id)) for item_id in chunk)
        for item_id, front in col.db.all(sql_tmpl.format(ids=id_list)):
            note_data[item_id] = front
    return note_data


def _front_index_for_model(col, mid, model_cache):
    if mid not in model_cache:
        model = col.models.get(mid)
        idx = 0
        if model:
            for fld in model['flds']:
                if fld['name'] == "Front":
                    idx = fld['ord']
                    break
        model_cache[mid] = idx
    return model_cache[mid]


def _fetch_front_fields(col, all_sorted_ids, is_notes_mode):
    if _all_models_front_at_zero(col):
        return _fetch_first_fields_fast(col, all_sorted_ids, is_notes_mode)

    note_data = {}
    model_cache = {}

    for i in range(0, len(all_sorted_ids), _CHUNK_SIZE):
        chunk = all_sorted_ids[i : i + _CHUNK_SIZE]
        id_list = ",".join(str(int(item_id)) for item_id in chunk)

        if is_notes_mode:
            rows = col.db.all(f"select id, mid, flds from notes where id in ({id_list})")
        else:
            rows = col.db.all(
                f"select c.id, n.mid, n.flds from cards c join notes n on c.nid = n.id where c.id in ({id_list})"
            )

        for item_id, mid, flds in rows:
            idx = _front_index_for_model(col, mid, model_cache)
            flds_list = flds.split('\x1f')
            if idx < len(flds_list):
                note_data[item_id] = flds_list[idx]

    return note_data


def _search_fronts(context, col, ids, notes_mode):
    """Consume field zero from highlight_search_matches when available."""
    shared = getattr(context, "__dict__", {}).pop("_anki_search_fronts", None)
    if shared and shared[0] is col and shared[1:3] == (notes_mode, context.search):
        if _all_models_front_at_zero(col):
            fronts = shared[3]
            missing = [item for item in ids if item not in fronts]
            if missing:
                fronts.update(_fetch_first_fields_fast(col, missing, notes_mode))
            return fronts
    return _fetch_front_fields(col, ids, notes_mode)


def on_browser_did_search(search_context):
    """
    Hook to perform two-tiered reordering of search results:
    Tier 1: Matches in the Front field (appears first)
    Tier 2: Matches in other fields (appears second)
    Both tiers preserve Anki's original sort order.

    Within Tier 1, we further rank matches:
    - Exact match (highest)
    - Word match
    - Partial match (single word)
    - Non-word partial match (lowest in Tier 1)
    """
    try:
        query = search_context.search
        if not query:
            return

        terms = extract_terms(query)
        if not terms:
            return

        all_sorted_ids = search_context.ids
        if not all_sorted_ids:
            return

        col = search_context.browser.col
        is_notes_mode = search_context.browser.table.is_notes_mode()

        # Fetch Front field data for all initially matched items
        note_data = _search_fronts(search_context, col, all_sorted_ids, is_notes_mode)

        scorer = make_front_scorer(terms)
        score_cache: dict[str, int] = {}
        tier_1 = []
        tier_2 = []
        score_map = {}

        for item_id in all_sorted_ids:
            front_text = note_data.get(item_id, "")
            score = score_cache.get(front_text)
            if score is None:
                score = scorer(front_text)
                score_cache[front_text] = score
            if score > 0:
                tier_1.append(item_id)
                score_map[item_id] = score
            else:
                tier_2.append(item_id)

        # Sort Tier 1 descending by score, maintaining stable sort
        if tier_1:
            tier_1 = sorted(tier_1, key=lambda x: score_map[x], reverse=True)

        # Reassign to context.ids so the browser table displays them in our tiered order
        search_context.ids = tier_1 + tier_2

    except Exception as e:
        # Log the error but continue execution by falling back to standard search
        print(f"[prioritize_front_field_search] API Error executing two-tiered sort: {e}")
        traceback.print_exc()


def init():
    try:
        from aqt.gui_hooks import browser_did_search

        browser_did_search.append(on_browser_did_search)
    except ImportError:
        logging.getLogger(__name__).warning(
            "Failed to import browser_did_search hook. Prioritize front field search will not be enabled."
        )


init()
