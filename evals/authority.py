"""score a ranker on the authority track. a ranker is f(item, k) -> [opinion ids], best first"""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / 'data/authority.json'


def items(split=None):
    return [i for i in json.loads(DATA.read_text())['items'] if split is None or i['split'] == split]


def score(ranked, its):
    n = len(its) or 1
    hit = {1: 0, 5: 0, 10: 0}; rr = 0.0
    for it in its:
        r = ranked[it['id']]; gold = set(it['gold'])
        pos = next((j for j, o in enumerate(r[:10]) if o in gold), None)
        if pos is not None:
            rr += 1 / (pos + 1)
            for k in hit:
                hit[k] += pos < k
    return {'n': len(its), 'hit@1': round(hit[1] / n, 3), 'hit@5': round(hit[5] / n, 3), 'hit@10': round(hit[10] / n, 3), 'mrr@10': round(rr / n, 3)}


def run_index(index, its, k=10):
    return {i['id']: [r['id'] for r in index.rank(i['query'], exclude=[i['citing_id']], before=i['citing_date'], limit=k)] for i in its}
