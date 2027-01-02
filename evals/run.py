#!/usr/bin/env python3
"""score the engine on the securities-fraud eval. six tracks, see docs/EVAL.md.

  python3 -m evals.run                     score the current engine
  python3 -m evals.run --out file.json     also save per-item results
  python3 -m evals.run --vs file.json      head to head against saved results from another version
  DOLUS_ENGINE=/path/to/checkout python3 -m evals.run --out old.json     score another version
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import re
import time

from evals import adapter as E
from evals import authority as A

DATA = Path(__file__).resolve().parent / 'data'
SPLITS = ('calibration', 'holdout', 'blind_holdout')
RULED = ('supported', 'partial')


def load(name):
    return json.loads((DATA / name).read_text())['items']


def verify():
    """every item must still be the exact text of a checksummed opinion"""
    repo = Path(__file__).resolve().parents[1]
    docs = {d['id']: d for d in json.loads((repo / 'data/flp_opinions.json').read_text())}
    sha = {i: hashlib.sha256(d['text'].encode()).hexdigest() for i, d in docs.items()}
    for it in load('signals.json') + load('matters.json') + load('defense.json'):
        if sha[it['document_id']] != it['source_sha256'] or docs[it['document_id']]['text'][it['start']:it['end']] != it['text']:
            raise ValueError('eval item does not match its source: ' + it['id'])
    for it in load('claims.json'):
        s = it['support']
        if sha[s['document_id']] != s['source_sha256'] or docs[s['document_id']]['text'][s['start']:s['end']] != s['quote']:
            raise ValueError('claim support does not match its source: ' + it['id'])
    for it in load('authority.json'):
        if sha[it['citing_id']] != it['source_sha256'] or any(g not in docs for g in it['gold']):
            raise ValueError('authority item does not match its source: ' + it['id'])


def prf(rows):
    tp = sum(len(e & g) for e, g in rows); fp = sum(len(g - e) for e, g in rows); fn = sum(len(e - g) for e, g in rows)
    p = tp / (tp + fp) if tp + fp else 0.0; r = tp / (tp + fn) if tp + fn else 0.0
    neg = [g for e, g in rows if not e]
    return {'n': len(rows), 'positives': sum(bool(e) for e, _ in rows), 'precision': round(p, 3), 'recall': round(r, 3),
            'f1': round(2 * p * r / (p + r), 3) if p + r else 0.0, 'false_alarm_rate': round(sum(map(bool, neg)) / len(neg), 3)}


# 1. issue spotting -------------------------------------------------------

def issue_spotting():
    per, out = {}, {}
    for it in load('signals.json'):
        got = sorted(s['id'] for s in E.intent(it['text'])['signals'])
        per[it['id']] = {'split': it['split'], 'expected': it['expected'], 'got': got}
    for sp in SPLITS:
        out[sp] = prf([(set(r['expected']), set(r['got'])) for r in per.values() if r['split'] == sp])
    return out, per


# 1b. defense facts ------------------------------------------------------

def defense():
    per, out = {}, {}
    for it in load('defense.json'):
        per[it['id']] = {'split': it['split'], 'expected': it['expected'], 'got': sorted({c['id'] for c in E.intent(it['text'])['counter_signals']})}
    for sp in SPLITS:
        rows = [(set(r['expected']), set(r['got'])) for r in per.values() if r['split'] == sp]
        if rows:
            out[sp] = prf(rows)
    return out, per


# 2. authority ------------------------------------------------------------

def authority():
    its = A.items()
    ranked = {i['id']: E.opinions(i['query'], exclude=(i['citing_id'],), before=i['citing_date']) for i in its}
    return {sp: A.score(ranked, [i for i in its if i['split'] == sp]) for sp in ('calibration', 'holdout')}, ranked


# 3. matters --------------------------------------------------------------

def cited_by():
    out = collections.defaultdict(set)
    for i in A.items():
        out[i['citing_id']].update(i['gold'])
    return out


def matter(it, gold):
    r = E.intent(it['text'], circuit=it['circuit'])
    status = {s['id']: s['status'] for s in r['signals']}
    defense = {c['id'] for c in r['counter_signals']}
    facts = E.factors(it['text'])
    quotes = [b['quote'] for s in r['signals'] for b in s['bindings'].values()] + [c['quote'] for c in r['counter_signals']]
    checks = []
    for c in it['criteria']:
        ok = {'signal': lambda: c['id'] in status, 'defense': lambda: c['id'] in defense, 'factor': lambda: c['id'] in facts,
              'trap': lambda: status.get(c['id']) not in RULED}[c['kind']]()
        checks.append({**c, 'pass': bool(ok)})
    checks.append({'kind': 'grounded', 'id': 'every quote is exact', 'pass': all(q in it['text'] for q in quotes)})
    if gold:
        top = E.opinions(it['text'], exclude=(it['document_id'],), before=it['date'])
        checks.append({'kind': 'authority', 'id': 'finds a case this court relied on', 'pass': bool(set(top) & gold)})
    return checks


def matters():
    gold = cited_by(); per = {}
    for it in load('matters.json'):
        per[it['id']] = {'split': it['split'], 'case': it['case'], 'checks': matter(it, gold.get(it['document_id'], set()))}
    out = {}
    for sp in SPLITS:
        rows = [r['checks'] for r in per.values() if r['split'] == sp]
        flat = [c for r in rows for c in r]
        kinds = {k: [c['pass'] for c in flat if c['kind'] == k] for k in ('signal', 'defense', 'factor', 'trap', 'grounded', 'authority')}
        out[sp] = {'matters': len(rows), 'criteria': len(flat), 'criteria_passed': round(sum(c['pass'] for c in flat) / len(flat), 3),
                   'all_pass': f"{sum(all(c['pass'] for c in r) for r in rows)}/{len(rows)}",
                   'by_kind': {k: f'{sum(v)}/{len(v)}' for k, v in kinds.items() if v}}
    return out, per


# 4. stress ---------------------------------------------------------------

def _lower(s):
    s = re.sub(r'\s+', ' ', re.sub(r'(?<=\w)-\s*\n\s*(?=\w)', '', s)).strip()
    return s if re.match(r'(?:[A-Z][a-z]+ (?:[A-Z]|sold|made|approved|knew)|[A-Z]{2,}|I )', s) else s[:1].lower() + s[1:]


def stress():
    """change one legally decisive thing in a real allegation and check the answer moves the right way"""
    tests = []
    for it in load('signals.json'):
        for sig in it['expected']:
            t = _lower(it['text'])
            tests.append(('denied', it, sig, f'The complaint does not allege that {t}', lambda r, g=sig: r.get(g) not in RULED))
            tests.append(('other case', it, sig, f'In Ronconi v. Larkin, 253 F.3d 423, 434 (9th Cir. 2001), the court explained that {t}', lambda r, g=sig: r.get(g) not in RULED))
    per = {}
    for name, it, sig, text, ok in tests:
        r = {s['id']: s['status'] for s in E.intent(text)['signals']}
        per[f"{name}:{it['id']}:{sig}"] = {'test': name, 'split': it['split'], 'pass': bool(ok(r))}
    # timing: the same sale and restatement, only the dates move
    sale = 'On March {d}, 2021 the chief financial officer sold 60% of his holdings. '
    for name, text, ok in [
        ('timing', sale.format(d=1) + 'On March 20, 2021 the company announced a restatement.', lambda s: s and s['status'] == 'supported' and s['intervals'] and s['intervals'][0]['days'] == 19),
        ('timing', sale.format(d=1) + 'The weather was mild that spring. Analysts met in May. The plant reopened in June. On November 20, 2022 the company announced a restatement.', lambda s: not s or s['status'] != 'supported'),
        ('timing', 'On March 20, 2021 the company announced a restatement. On July 1, 2021 the chief financial officer sold 60% of his holdings.', lambda s: not s or s['status'] != 'supported'),
        ('wrong seller', 'The plaintiff pension fund sold 250,000 shares of common stock two weeks before the company announced a restatement.', lambda s: not s or s['status'] not in RULED),
        ('wrong seller', 'The company sold 4,000,000 shares of common stock in a public offering two weeks before it announced a restatement.', lambda s: not s or s['status'] != 'supported'),
    ]:
        s = next((x for x in E.intent(text)['signals'] if x['id'] == 'suspicious_trading_timing'), None)
        per[f'{name}:{len(per)}'] = {'test': name, 'split': 'holdout', 'pass': bool(ok(s))}
    # three turns on real facts: complaint, then the defense facts, then a court filing that withdraws nothing.
    # the signal has to survive and the defense facts have to show up beside it
    replies = {'suspicious_trading_timing': ('The sales were made pursuant to a pre-existing 10b5-1 plan. Defendants increased their holdings over the same period.', {'preplanned_trading', 'retained_holdings'}),
               'contrary_internal_information': ('The company disclosed the risk in its risk factors before the class period.', {'risk_was_disclosed'}),
               'concealment': ('The board hired outside counsel and self-reported the matter to the SEC.', {'good_faith_response'})}
    for it in load('signals.json'):
        for sig in it['expected']:
            if sig not in replies:
                continue
            reply, want = replies[sig]; base = re.sub(r'\s+', ' ', it['text']).strip().rstrip('.') + '. '
            one = {s['id'] for s in E.intent(base)['signals']}
            two = E.intent(base + reply)
            listed = next((s for s in two['signals'] if s['id'] == sig), None)
            per[f"amended:{it['id']}:{sig}"] = {'test': 'answer filed', 'split': it['split'],
                                                'pass': bool(sig in one and listed and want <= {o['id'] for o in listed['opposing']})}
    out = {}
    for sp in SPLITS:
        rows = [r for r in per.values() if r['split'] == sp]
        by = {t: [r['pass'] for r in rows if r['test'] == t] for t in dict.fromkeys(r['test'] for r in rows)}
        out[sp] = {'n': len(rows), 'passed': round(sum(r['pass'] for r in rows) / len(rows), 3), 'by_test': {t: f'{sum(v)}/{len(v)}' for t, v in by.items()}}
    return out, per


# 5. claims ---------------------------------------------------------------

def claims():
    per = {}
    for it in load('claims.json'):
        st = E.intent('The chief financial officer sold shares.', it['statute'], it['circuit'])['statute']
        per[it['id']] = {'pass': st['scienter'] == it['expect'] and it.get('note_has', '') in st['circuit_note'].lower()}
    return {'n': len(per), 'passed': f"{sum(r['pass'] for r in per.values())}/{len(per)}"}, per


# head to head ------------------------------------------------------------

def head_to_head(new, old):
    """per holdout matter, which version meets more of the checklist. per holdout authority question, which ranks the cited case higher"""
    res = {}
    w = collections.Counter()
    for k, r in new['matters']['items'].items():
        if r['split'] == 'calibration':
            continue
        a = sum(c['pass'] for c in r['checks']); b = sum(c['pass'] for c in old['matters']['items'][k]['checks'])
        w['new' if a > b else 'old' if b > a else 'tie'] += 1
    res['held-out matters'] = dict(w)
    w = collections.Counter()
    for it in A.items('holdout'):
        def pos(v):
            return next((j for j, o in enumerate(v['authority']['items'][it['id']][:10]) if o in it['gold']), 99)
        a, b = pos(new), pos(old)
        w['new' if a < b else 'old' if b < a else 'tie'] += 1
    res['holdout authority questions'] = dict(w)
    return res


def run():
    verify()
    out, t0 = {}, time.time()
    E.catalog(); out['load_seconds'] = round(time.time() - t0, 1)
    for name, fn in (('issue_spotting', issue_spotting), ('defense', defense), ('authority', authority), ('matters', matters), ('stress', stress), ('claims', claims)):
        t = time.time(); summary, items = fn()
        out[name] = {'summary': summary, 'items': items, 'seconds': round(time.time() - t, 1)}
    return out


def show(out):
    for name in ('issue_spotting', 'defense', 'authority', 'matters', 'stress', 'claims'):
        print(f"\n{name}  ({out[name]['seconds']}s)")
        s = out[name]['summary']
        if name == 'claims':
            print('  ', s); continue
        for sp, v in s.items():
            print(f'  {sp:14}', '  '.join(f'{k} {x}' for k, x in v.items() if not isinstance(x, dict)))
            for x in v.values():
                if isinstance(x, dict):
                    print(' ' * 17 + '  '.join(f'{k} {y}' for k, y in x.items()))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out'); ap.add_argument('--vs')
    a = ap.parse_args()
    o = run(); show(o)
    if a.vs:
        print('\nhead to head'); [print('  ', k, v) for k, v in head_to_head(o, json.loads(Path(a.vs).read_text())).items()]
    if a.out:
        Path(a.out).write_text(json.dumps(o, indent=1))
