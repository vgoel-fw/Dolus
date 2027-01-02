"""drives an engine for the eval. ENGINE can point at another checkout, so an old version and the
current one are scored by the same code."""
import json
import os
from pathlib import Path
import sys

ROOT = Path(os.environ.get('DOLUS_ENGINE') or Path(__file__).resolve().parents[1])
if str(ROOT) != sys.path[0]:
    sys.path.insert(0, str(ROOT))

from app.fusion import analyze_intent          # noqa: E402
from app.engine import draft                   # noqa: E402
from app.source_catalog import SourceCatalog   # noqa: E402

TAX = json.loads((ROOT / 'data/taxonomy.json').read_text())
_cat = None


def catalog():
    global _cat
    if _cat is None:
        _cat = SourceCatalog(ROOT / 'data/flp_opinions.json', TAX, cache_dir=ROOT / 'var')
    return _cat


def opinions(query, exclude=(), before=None, k=10):
    c = catalog()
    if hasattr(c, 'opinions'):
        return [r['id'] for r in c.opinions.rank(query, exclude=exclude, before=before, limit=k)]
    from app.passages import search_passages
    date = {d['id']: d['date'] for d in c.documents}
    pool = [p for p in c.passages if p['document_id'] not in exclude and (before is None or date[p['document_id']] <= before)]
    seen = []
    for r in search_passages(query[:10000], pool, None, max(1, len(pool))):
        if r['document_id'] not in seen:
            seen.append(r['document_id'])
            if len(seen) >= k:
                break
    return seen


def intent(text, statute='10b', circuit='9'):
    return analyze_intent(text, statute, circuit)


def factors(text):
    return {k for k, v in draft(text, TAX)['factors'].items() if v['status'] == 'present'}
