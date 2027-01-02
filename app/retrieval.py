"""opinion retrieval: inverted bm25 index over passages, plus what later courts say a case stands for.

two sources of evidence per opinion:
  text    its own passages, bm25 over stems, bigrams and legal concepts
  cited   sentences in other opinions that cite it ("stock sales are suspicious when dramatically
          out of line with prior trading", citing Silicon Graphics). this is how courts describe the case,
          so it is often closer to an allegation than the opinion's own wording.

everything is exact counting, no model. postings make a query touch only passages that share a term.
"""
from array import array
from collections import Counter, defaultdict
import math
import re

from .encoder import stem, concepts, _STOP

K1, B = 1.2, 0.6
# picked on the calibration split of evals/data/authority.json only
WEIGHTS = {'text': 1.0, 'cited': 0.5, 'second': 0.5}
_WORD = re.compile(r"[a-z0-9]+(?:['’-][a-z0-9]+)*")
# words in nearly every opinion; they cost postings and carry nothing
_COMMON = set('court courts plaintiff plaintiffs defendant defendants complaint claim claims case district circuit cir see id also alleged allege alleges allegation allegations securities act section rule f.2d f.3d app supp holding held must'.split())


def terms(text):
    text = re.sub(r'(?<=\w)-\s*\n\s*(?=\w)', '', text.lower())
    words = [w for w in _WORD.findall(text) if w not in _STOP and len(w) > 1]
    stems = [stem(w.replace('’', "'").split("'")[0]) for w in words]
    out = Counter(s for s, w in zip(stems, words) if w not in _COMMON and not s.isdigit())
    for a, b in zip(stems, stems[1:]):
        if not (a.isdigit() or b.isdigit()):
            out[a + '_' + b] += 1
    for w in words:
        for c in concepts(w):
            out['#' + c] += 1
    return out


def _weight(term):
    return 0.35 if term[0] == '#' else 0.6 if '_' in term else 1.0


class Index:
    """bm25 over (owner, text) units. owner is the opinion the unit is evidence for."""

    def __init__(self, units):
        self.owner = [u[0] for u in units]
        self.source = [u[2] if len(u) > 2 else None for u in units]
        post, lengths = defaultdict(lambda: (array('l'), array('f'))), []
        for i, u in enumerate(units):
            tf = terms(u[1]); n = sum(c for t, c in tf.items() if '_' not in t and t[0] != '#'); lengths.append(n)
            for t, c in tf.items():
                ids, tfs = post[t]; ids.append(i); tfs.append(c)
        self.n = len(units); avg = (sum(lengths) / self.n) if self.n else 1.0
        self.norm = [K1 * (1 - B + B * n / avg) for n in lengths]
        # singletons among bigrams can only match themselves, drop them to keep memory down
        self.post = {t: p for t, p in post.items() if not ('_' in t and len(p[0]) < 2)}

    def scores(self, query_terms):
        acc = {}
        for t, qn in query_terms.items():
            p = self.post.get(t)
            if p is None:
                continue
            df = len(p[0])
            if df > 0.5 * self.n and self.n > 50:
                continue
            w = _weight(t) * math.log(1 + (self.n - df + 0.5) / (df + 0.5)) * (1 + math.log(qn))
            for i, tf in zip(*p):
                acc[i] = acc.get(i, 0.0) + w * tf * (K1 + 1) / (tf + self.norm[i])
        return acc


_CITE = re.compile(r'(\d{1,4})\s+(F\.\s?(?:2d|3d|4th))\s+(at\s+)?(\d{1,4})')
# pre-amendment or docket-only citations, so cites to the reported version still resolve
ALIAS = {'cl-3064395': ['552 F.3d 981'], 'cl-7080631': ['216 F.3d 300'], 'cl-4760008': ['962 F.3d 405'],
         'cl-4871940': ['993 F.3d 1097'], 'cl-1199789': ['540 F.3d 1049']}


def citing_contexts(docs):
    """(cited id, sentence(s) the cite supports, citing id) for every cite between held opinions"""
    full, vols = {}, defaultdict(list)
    for d in docs:
        for c in [d.get('citation', '')] + ALIAS.get(d['id'], []):
            m = re.match(r'(\d+) (F\.\s?(?:2d|3d|4th)) (\d+)', c or '')
            if m:
                rep = m[2].replace(' ', ''); full[(m[1], rep, int(m[3]))] = d['id']; vols[(m[1], rep)].append((int(m[3]), d['id']))
    out = []
    for d in docs:
        text = d['text']
        for m in _CITE.finditer(text):
            vol, rep, page = m[1], m[2].replace(' ', ''), int(m[4])
            if m[3]:
                near = [(p, i) for p, i in vols.get((vol, rep), []) if p <= page <= p + 45]
                cited = max(near)[1] if near else None
            else:
                cited = full.get((vol, rep, page))
            if cited and cited != d['id']:
                # text before the cite is the proposition; the parenthetical after it is the court's own summary
                after = text[m.end():m.end() + 420]
                par = re.search(r'\((?!\d|9th|2d|2nd|en banc|citation|internal|emphasis|quot)([^()]{30,380})\)', after)
                out.append((cited, text[max(0, m.start() - 480):m.start()] + (' ' + par[1] if par else ''), d['id']))
    return out


class OpinionIndex:
    def __init__(self, documents, passages):
        self.docs = {d['id']: d for d in documents}
        self.passages = passages
        self.text = Index([(p['document_id'], p['text']) for p in passages])
        ctx = citing_contexts(documents)
        self.cited = Index(ctx)
        self._ctx = [' '.join(c[1].split()) for c in ctx]
        self.in_degree = Counter(self.cited.owner)

    def rank(self, query, exclude=(), before=None, circuit=None, limit=10):
        """opinions for a proposition or fact pattern, best first, each with its best passage"""
        qt = terms(query)
        if not qt:
            return []
        exclude = set(exclude)

        def allowed(doc_id):
            d = self.docs[doc_id]
            return doc_id not in exclude and (before is None or d.get('date', '') <= before) and (circuit is None or d['circuit'] == circuit)

        text, best = defaultdict(list), {}
        for i, s in self.text.scores(qt).items():
            o = self.text.owner[i]
            text[o].append(s)
            if o not in best or s > best[o][0]:
                best[o] = (s, i)
        cited, ctx = defaultdict(list), {}
        for i, s in self.cited.scores(qt).items():
            o = self.cited.owner[i]
            if self.cited.source[i] in exclude:
                continue
            cited[o].append(s)
            if o not in ctx or s > ctx[o][0]:
                ctx[o] = (s, i)
        pool = [o for o in set(text) | set(cited) if allowed(o)]
        if not pool:
            return []

        def agg(v):
            v = sorted(v, reverse=True)[:3]
            return v[0] + WEIGHTS['second'] * sum(v[1:]) / 2 if v else 0.0
        t = {o: agg(text.get(o, [])) for o in pool}; c = {o: agg(cited.get(o, [])) for o in pool}
        mt, mc = max(t.values()) or 1.0, max(c.values()) or 1.0
        scored = sorted(((WEIGHTS['text'] * t[o] / mt + WEIGHTS['cited'] * c[o] / mc, o) for o in pool), key=lambda x: (-x[0], x[1]))
        top = WEIGHTS['text'] + WEIGHTS['cited']
        return [{'id': o, 'score': round(s / top, 4), 'text_score': round(t[o] / mt, 4), 'cited_score': round(c[o] / mc, 4),
                 'passage': self.passages[best[o][1]] if o in best else None,
                 'cited_for': {'text': self.cited_text(ctx[o][1]), 'by': self.cited.source[ctx[o][1]]} if o in ctx else None} for s, o in scored[:limit]]

    def top_passages(self, query, circuit=None, n=200):
        """[(passage, bm25 relative to the best one)], best first"""
        hits = [(s, i) for i, s in self.text.scores(terms(query)).items() if circuit is None or self.passages[i]['circuit'] == circuit]
        hits = sorted(hits, key=lambda x: (-x[0], x[1]))[:n]
        return [(self.passages[i], s / hits[0][0]) for s, i in hits]

    def cited_text(self, i):
        return self._ctx[i]
