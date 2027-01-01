import json

from aqt.browser import Browser
from aqt.editor import Editor
from aqt.gui_hooks import browser_did_search, editor_did_load_note

from .core import ENTITY_PATTERN, extract_search_terms

_last_search_query = ""


def on_browser_did_search(search_context):
    global _last_search_query
    _last_search_query = search_context.search


def on_editor_did_load_note(editor: Editor) -> None:
    global _last_search_query

    if not isinstance(editor.parentWindow, Browser):
        return

    browser = editor.parentWindow

    try:
        search_edit = browser.form.searchEdit
        query = (
            search_edit.currentText() if hasattr(search_edit, 'currentText') else search_edit.text()
        )
        if not query or not query.strip():
            query = _last_search_query
    except Exception as e:
        print(f"Error getting search edit text: {e}")
        query = _last_search_query

    terms = extract_search_terms(query)
    if not terms and getattr(editor, "_hsm_active", False) is not True:
        return

    terms_json = json.dumps(terms)

    # Highlight using CSS highlights API (modern browsers) + fallback
    script = f"""
(function() {{
    const terms = {terms_json};
    window.__hsmCancel?.();
    // A WebView open before Sync may still have the original retry timer.
    if (window.__hsmTimer) {{
        clearTimeout(window.__hsmTimer);
        window.__hsmTimer = null;
    }}

    // Remove existing highlights
    if (CSS.highlights && CSS.highlights.has('hsm')) {{
        CSS.highlights.delete('hsm');
    }}
    document.getElementById('hsm-style')?.remove();
    if (!terms.length || !CSS.highlights) return;
    const selector = '.rich-text-editable, .editing-area, anki-editable';
    
    const escapeRegex = (s) => s.replace(/[.*+?^${{}}()|[\\]\\\\]/g, '\\\\$&');
    // Group 1 consumes HTML entities so terms never match inside them
    // (e.g. searching "BSP" must not hit "&nbsp;" in the HTML source view).
    const regex = new RegExp('({ENTITY_PATTERN})|(' + terms.map(escapeRegex).join('|') + ')', 'gi');

    function findRanges(root) {{
        const ranges = [];
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null, false);
        let node;
        while (node = walker.nextNode()) {{
            const text = node.nodeValue;
            if (!text || text.trim().length === 0) continue;
            regex.lastIndex = 0;
            let match;
            while ((match = regex.exec(text)) !== null) {{
                if (match[1]) continue;
                const range = new Range();
                range.setStart(node, match.index);
                range.setEnd(node, match.index + match[0].length);
                ranges.push(range);
            }}
        }}
        return ranges;
    }}
    
    function applyHighlights() {{
        const allRanges = [];
        document.querySelectorAll(selector).forEach(field => {{
            const root = field.shadowRoot || field;
            allRanges.push(...findRanges(root));
        }});
        
        if (allRanges.length > 0) {{
            const highlight = new Highlight(...allRanges);
            CSS.highlights.set('hsm', highlight);
            
            if (!document.getElementById('hsm-style')) {{
                const style = document.createElement('style');
                style.id = 'hsm-style';
                style.textContent = '::highlight(hsm) {{ background-color: rgba(0, 188, 212, 0.3); border-bottom: 2px solid #00bcd4; }}';
                document.head.appendChild(style);
            }}
            return true;
        }}
        return false;
    }}
    
    // Svelte can mount or populate the fields after editor_did_load_note.
    window.__hsmTimer = setTimeout(() => {{
        window.__hsmTimer = null;
        if (applyHighlights()) return;
        const observer = new MutationObserver(records => {{
            if (window.__hsmTimer) return;
            const changed = records.some(record =>
                record.target.getRootNode().host?.matches(selector) ||
                record.target.parentElement?.closest(selector) ||
                record.target.matches?.(selector) ||
                [...record.addedNodes].some(n => n.matches?.(selector) || n.querySelector?.(selector))
            );
            if (!changed) return;
            window.__hsmTimer = setTimeout(() => {{
                window.__hsmTimer = null;
                if (applyHighlights()) cancel();
                else observeFields();
            }}, 100);
        }});
        const observeFields = () => {{
            const options = {{ childList: true, subtree: true, characterData: true }};
            observer.observe(document.body, options);
            document.querySelectorAll(selector).forEach(field => {{
                if (field.shadowRoot) observer.observe(field.shadowRoot, options);
            }});
        }};
        const cancel = window.__hsmCancel = () => {{
            observer.disconnect();
            clearTimeout(expiry);
            clearTimeout(window.__hsmTimer);
            window.__hsmTimer = window.__hsmCancel = null;
        }};
        const expiry = setTimeout(cancel, 2000);
        observeFields();
    }}, 100);
}})();
"""
    try:
        editor.web.eval(script)
        editor._hsm_active = bool(terms)
    except Exception as e:
        print(f"Error evaluating JS: {e}")


def init_editor():
    browser_did_search.append(on_browser_did_search)
    editor_did_load_note.append(on_editor_did_load_note)
