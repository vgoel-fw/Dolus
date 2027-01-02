#!/usr/bin/env python3
"""build the authority track: a court states a proposition and cites a case we hold. hide the
citation and the case name, keep the proposition. the gold answer is the case the court cited,
so the label comes from the judge, not from us.

  python3 -m evals.build_authority
"""
import collections
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'evals/data/authority.json'
# reporter cites for opinions whose stored citation is a docket number or the pre-amendment cite
ALIAS = {'cl-3064395': ['552 F.3d 981'], 'cl-7080631': ['216 F.3d 300'], 'cl-4760008': ['962 F.3d 405'],
         'cl-4871940': ['993 F.3d 1097'], 'cl-1199789': ['540 F.3d 1049']}
REP = r'F\.\s?(?:2d|3d|4th)'
CITE = re.compile(r'(\d{1,4})\s+(' + REP + r')\s+(at\s+)?(\d{1,4})')
# only propositions about securities fraud, not boilerplate like standards of review
TOPIC = re.compile(r'scienter|strong inference|reckless|motive|insider|stock sales?|shares|disclos|mislead|material|confidential (?:witness|source)|PSLRA|Reform Act|10b|loss causation|forward-looking|safe harbor|falsity|false|restate|fraud|knowledge|corporate officer|core operations|puff|control person|manipulat|resign|auditor|accounting|class period', re.I)
STRIP = [
    r'\((?:[^()]|\([^()]*\))*\)',                                        # parentheticals
    r'\b\d{1,4}\s+(?:F\.\s?(?:2d|3d|4th)|F\. ?Supp\. ?(?:2d|3d)?|U\.S\.|S\. ?Ct\.|L\. ?Ed\. ?(?:2d)?|WL|Fed\. ?App.?x\.?)\s*(?:at\s*)?[\d\-–, n.*]*',
    r'\b(?:See|Accord|Cf\.|But see|see also|e\.g\.|citing|quoting|id\.|Id\.)(?: also)?,?(?: at \d+)?',
    r'(?:In re |In Re )?(?:[A-Z][\w.&\'’\-]*,? ){1,8}v\.? (?:[A-Z][\w.&\'’\-]*,? ?){1,8}',
    r'In [Rr]e (?:[A-Z][\w.&\'’\-]*,? ?){1,8}',
    r'\*\d+',
]
GENERIC = {'inc', 'corp', 'co', 'ltd', 'llc', 'lp', 'in', 're', 'securities', 'litigation', 'the', 'of', 'and', 'v', 'group', 'company', 'fund', 'pension', 'systems', 'united', 'states', 'sec', 'retirement', 'plan', 'trust', 'holdings', 'capital', 'management', 'national', 'bank', 'american', 'new', 'york', 'first', 'international', 'financial', 'services', 'partners', 'investment', 'city', 'board', 'exchange', 'commission', 'local', 'employees', 'system', 'individually', 'behalf', 'others', 'similarly', 'situated', 'similar', 'representative', 'by', 'on', 'all', 'as', 'ag', 'no', 'time', 'john', 'david', 'state', 'teachers', 'public', 'general', 'industries', 'stock'}


def first_pages(docs):
    full, vols = {}, collections.defaultdict(list)
    for d in docs:
        for c in [d.get('citation', '')] + ALIAS.get(d['id'], []):
            m = re.match(r'(\d+) (' + REP + r') (\d+)', c or '')
            if m:
                rep = m[2].replace(' ', '')
                full[(m[1], rep, int(m[3]))] = d['id']
                vols[(m[1], rep)].append((int(m[3]), d['id']))
    return full, vols


def resolve(m, full, vols):
    vol, rep, at, page = m[1], m[2].replace(' ', ''), m[3], int(m[4])
    if not at:
        return full.get((vol, rep, page))
    near = [(p, i) for p, i in vols.get((vol, rep), []) if p <= page <= p + 45]
    return max(near)[1] if near else None


def name_words(docs):
    out = {}
    for d in docs:
        out[d['id']] = {w for w in re.findall(r"[a-z]{4,}", d['name'].lower()) if w not in GENERIC}
    return out


def proposition(text, pos, hide):
    """the one or two sentences the cite supports, with cites and case names removed"""
    left = text[max(0, pos - 900):pos]
    left = re.sub(r'(?<=\w)-\s*\n\s*(?=\w)', '', left)
    left = re.sub(r'\s+', ' ', left)
    for p in STRIP:
        left = re.sub(p, ' ', left)
    left = re.sub(r'\b(?:' + '|'.join(map(re.escape, hide)) + r')\b[’\']?s?,?', ' ', left, flags=re.I) if hide else left
    left = re.sub(r'\s+([,.;:])', r'\1', re.sub(r'\s+', ' ', left))
    left = re.sub(r'([,;:.])(?:\s*[,;:.])+', r'\1', left).strip(' ,;:')
    sents = [s for s in re.split(r'(?<=[.!?”"])\s+(?=[A-Z“"\[])', left) if len(re.findall(r'[A-Za-z]{3,}', s)) >= 6]
    return ' '.join(sents[-2:]).strip()[-600:]


def split_of(doc_id):
    return 'calibration' if int(hashlib.sha256(doc_id.encode()).hexdigest(), 16) % 5 < 2 else 'holdout'


def build():
    docs = json.loads((ROOT / 'data/flp_opinions.json').read_text())
    full, vols = first_pages(docs); names = name_words(docs); date = {d['id']: d['date'] for d in docs}
    items = {}
    for d in docs:
        for m in CITE.finditer(d['text']):
            gold = resolve(m, full, vols)
            if not gold or gold == d['id'] or date[gold] > d['date'] or names[gold] & names[d['id']]:
                continue
            q = proposition(d['text'], m.start(), names[gold])
            if len(re.findall(r'[A-Za-z]{3,}', q)) < 12 or len(TOPIC.findall(q)) < 2:
                continue
            key = (d['id'], q[-160:])
            it = items.setdefault(key, {'id': f"auth:{d['id']}:{m.start()}", 'citing_id': d['id'], 'citing_case': d['name'], 'citing_date': d['date'],
                                        'circuit': d['circuit'], 'source_url': d['source_url'], 'source_sha256': d['sha256'], 'cite_offset': m.start(),
                                        'query': q, 'gold': [], 'split': split_of(d['id'])})
            if gold not in it['gold']:
                it['gold'].append(gold)
    out = []
    per = collections.Counter()
    for it in items.values():        # no opinion contributes more than 12 questions
        if per[it['citing_id']] < 12:
            per[it['citing_id']] += 1; out.append(it)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({'notice': 'propositions from real opinions with the citation and case name removed. gold = the corpus opinion(s) the court cited for it. generated by evals/build_authority.py',
                               'split_rule': 'by citing opinion, sha256(id) % 5 < 2 is calibration, the rest is holdout', 'items': out}, indent=1))
    return out


if __name__ == '__main__':
    its = build()
    c = collections.Counter(i['split'] for i in its)
    print(len(its), dict(c), len({i['citing_id'] for i in its}), 'citing opinions', len({g for i in its for g in i['gold']}), 'cited opinions')
    for i in its[::max(1, len(its) // 8)]:
        print('-', i['split'], i['gold'], '|', i['query'][:260])
