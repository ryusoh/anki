#!/usr/bin/env python3
"""Generate PageRank report for recently reviewed cards.

Usage:
    python3 graph/pagerank_report.py          # latest reviewed day
    python3 graph/pagerank_report.py -a       # all days
    python3 graph/pagerank_report.py --all    # all days
"""

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

# Allow running this script directly (python3 graph/pagerank_report.py).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from graph._paths import ANKI_ADDONS_DIR

BASE = ANKI_ADDONS_DIR
GRAPH_FILE = BASE / 'graph/graph_data.json'
HISTORY_FILE = BASE / 'graph/history_data.json'
OUTPUT_DIR = BASE / 'data/pagerank'
LABEL_TRUNCATE_LEN = 60


def _format_deck_name(deck):
    """Replace Anki's internal nested-deck separator with ``::``."""
    return deck.replace('\x1f', '::')


def _collapse_whitespace(text):
    """Collapse newlines and repeated whitespace into single spaces."""
    return ' '.join(text.split())


def _escape_markdown_cell(text):
    """Escape text for safe inclusion inside a Markdown table cell."""
    text = _collapse_whitespace(text)
    return text.replace('|', '\\|').replace('<', '&lt;').replace('>', '&gt;')


def _escape_markdown_item(text):
    """Escape text for safe inclusion as a Markdown bullet list item."""
    text = _collapse_whitespace(text)
    text = re.sub(r'([\\`*_\[\]<>|])', r'\\\1', text)
    if text.startswith(('#', '-', '+')):
        text = '\\' + text
    return text


def _deduplicate_concepts(connected):
    """Deduplicate connected notes by normalized front text, skipping truncated labels."""
    unique_concepts = []
    seen_concepts = set()
    collapsed = 0
    for c in connected:
        front = c['front']
        if len(front) >= LABEL_TRUNCATE_LEN:
            unique_concepts.append(c)
            continue
        concept = _normalize_concept(front)
        if not concept:
            unique_concepts.append(c)
            continue
        if concept in seen_concepts:
            collapsed += 1
            continue
        seen_concepts.add(concept)
        unique_concepts.append(c)
    return unique_concepts, collapsed


def _normalize_concept(text):
    """Normalize text for concept deduplication (strip punctuation, lower, etc)."""
    # Remove HTML tags
    text = re.sub(r'<[^>]+>', '', text)
    # Remove common punctuation and whitespace
    text = re.sub(r'[?？!！.。,，:;：；()（）[\]【】\s]+', '', text)
    return text.lower().strip()


def load_data():
    """Load graph and history data."""
    with open(GRAPH_FILE, 'r') as f:
        graph = json.load(f)
    with open(HISTORY_FILE, 'r') as f:
        history = json.load(f)
    return graph, history


def build_link_counts(links):
    """Count incoming and outgoing links per node."""
    counts = defaultdict(lambda: {'in': 0, 'out': 0})
    for lk in links:
        s = lk.get('source', lk.get('s'))
        t = lk.get('target', lk.get('t'))
        if s and t:
            counts[s]['out'] += 1
            counts[t]['in'] += 1
    return counts


def _format_connected_section(connected, top_n):
    """Sort, deduplicate, and format the connected-notes Markdown table."""
    connected.sort(key=lambda c: (-c['pagerank'], -c['links_in'], c['front'], c['id']))
    connected, collapsed = _deduplicate_concepts(connected)

    heading = f'### Top {top_n} Connected (by PageRank' if top_n else '### Connected (by PageRank'
    if collapsed:
        noun = 'duplicate' if collapsed == 1 else 'duplicates'
        heading += f', {collapsed} {noun} collapsed'
    heading += ')\n'

    if top_n:
        connected = connected[:top_n]

    lines = [
        heading,
        '| # | Front | PageRank | In-Links | Out-Links |',
        '|---|-------|----------|----------|-----------|',
    ]
    for i, c in enumerate(connected, 1):
        pr = f"{c['pagerank']:.8f}"
        front = _escape_markdown_cell(c['front'])
        lines.append(f'| {i} | {front} | {pr} | {c["links_in"]} | {c["links_out"]} |')
    lines.append('')
    return lines


def generate_report(date, card_ids, nodes_by_id, link_counts, top_n=None):
    """Generate markdown report for a single day, or all time top N."""
    # Collect reviewed notes with their data
    notes = []
    for cid in card_ids:
        node = nodes_by_id.get(cid)
        if not node:
            continue
        c_links = link_counts.get(cid, {'in': 0, 'out': 0})
        notes.append(
            {
                'id': cid,
                'front': node.get('label', node.get('l', '')),
                'deck': node.get('deck', node.get('d', 'Unknown')),
                'pagerank': node.get('pagerank', node.get('p', 0)),
                'links_in': c_links['in'],
                'links_out': c_links['out'],
                'links_total': c_links['in'] + c_links['out'],
            }
        )

    # Group by deck
    by_deck = defaultdict(list)
    for note in notes:
        by_deck[note['deck']].append(note)

    # Build markdown
    if top_n:
        lines = [f'# PageRank Report — All Time Top {top_n} ({len(notes)} total notes in graph)\n']
    else:
        lines = [f'# PageRank Report — {date} ({len(notes)} notes reviewed)\n']
    lines.append('_Per-deck PageRank (sums to 1.0 within each deck)._\n')

    for deck in sorted(by_deck.keys()):
        deck_notes = by_deck[deck]
        connected = [n for n in deck_notes if n['links_total'] > 0]
        isolated = [n for n in deck_notes if n['links_total'] == 0]

        lines.append(f'## {_format_deck_name(deck)} ({len(deck_notes)} notes)\n')

        if connected:
            lines.extend(_format_connected_section(connected, top_n))

        if isolated and not top_n:
            isolated.sort(key=lambda n: (n['front'], n['id']))
            lines.append('### Isolated (no connections)\n')
            for n in isolated:
                lines.append(f'- {_escape_markdown_item(n["front"])}')
            lines.append('')

    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description="Generate PageRank report")
    parser.add_argument(
        '-a', '--all', action='store_true', help='Generate reports for all historical dates'
    )
    parser.add_argument(
        '--top', type=int, help='Generate a single report for the top N cards of all time per deck'
    )
    args = parser.parse_args()

    graph, history = load_data()

    nodes_by_id = {}
    for n in graph['nodes']:
        nodes_by_id[n['id']] = n

    link_counts = build_link_counts(graph['links'])

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if args.top:
        # All time top N report
        card_ids = list(nodes_by_id.keys())
        report = generate_report(None, card_ids, nodes_by_id, link_counts, top_n=args.top)
        out_file = OUTPUT_DIR / f'top_{args.top}.md'
        with open(out_file, 'w', encoding='utf-8') as f:
            f.write(report)
        print(report)
        print(f'\nSaved to {out_file}')
        return

    dates = history['dates']
    if not dates:
        print('No review history found.')
        sys.exit(1)

    if args.all:
        targets = dates
    else:
        targets = [dates[-1]]

    for date in targets:
        card_ids = history['history'].get(date, [])
        if not card_ids:
            continue

        report = generate_report(date, card_ids, nodes_by_id, link_counts)
        out_file = OUTPUT_DIR / f'{date}.md'
        with open(out_file, 'w', encoding='utf-8') as f:
            f.write(report)

        if not args.all or date == targets[-1]:
            print(report)

    if args.all:
        print(f'\nGenerated {len(targets)} reports in {OUTPUT_DIR}')
    else:
        print(f'\nSaved to {OUTPUT_DIR / f"{targets[0]}.md"}')


if __name__ == '__main__':
    main()
