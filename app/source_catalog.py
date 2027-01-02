"""Read-only CourtListener source catalog, independent of case outcome cohorts."""
import hashlib
import json
import re
from pathlib import Path
from .retrieval import OpinionIndex
from urllib.parse import urlsplit
from .passages import build_passages, search_passages, public, tag

def tidy(text, limit=420):
    """last couple of sentences, starting at a sentence"""
    t = text[-limit:]
    m = re.search(r'(?<=[.!?”"])\s+(?=[A-Z“"])', t[:-80])
    return ('' if m or len(text) <= limit else '…') + (t[m.end():] if m else t)


class SourceCatalog:
    def __init__(self, path, taxonomy, cache_dir=None):  # cache_dir is unused now, kept for callers
        self.documents = json.loads(Path(path).read_text()) if Path(path).exists() else []
        if not isinstance(self.documents, list):
            raise ValueError('Source catalog must be a list.')
        seen = set()
        for document in self.documents:
            required = ('id','name','circuit','source_url','text','sha256','review_status')
            if not isinstance(document, dict) or any(not isinstance(document.get(k),str) for k in required):
                raise ValueError('Invalid source record.')
            if document['id'] in seen or document['circuit'] not in {'2','9'}:
                raise ValueError('Duplicate source or unsupported circuit.')
            seen.add(document['id'])
            url = urlsplit(document['source_url'])
            if url.scheme!='https' or url.netloc!='www.courtlistener.com' or not url.path.startswith('/opinion/'):
                raise ValueError('Source must link to a CourtListener opinion.')
            if hashlib.sha256(document['text'].encode()).hexdigest()!=document['sha256']:
                raise ValueError('Source text checksum mismatch.')
        self.by_document = {d['id']: d for d in self.documents}
        self.passages = build_passages(self.documents, taxonomy)
        self.by_passage = {p['id']: p for p in self.passages}
        self._opinions = None

    @property
    def opinions(self):
        # built on first use, about 6s for 142 opinions, then every query is milliseconds
        if self._opinions is None:
            self._opinions = OpinionIndex(self.documents, self.passages)
        return self._opinions

    def search(self, payload):
        query = payload.get('query')
        if not isinstance(query,str) or not query.strip() or len(query)>10000:
            raise ValueError('Supply a passage of 1–10,000 characters.')
        circuit=payload.get('circuit')
        if circuit not in (None,'2','9'):
            raise ValueError('Select Second Circuit, Ninth Circuit, or both.')
        limit=payload.get('limit',12)
        if type(limit) is not int or not 1<=limit<=30:
            raise ValueError('Result limit must be 1–30.')
        found=self.opinions.top_passages(query,circuit)
        results=search_passages(query,[p for p,_ in found],circuit,limit,{p['id']:w for p,w in found})
        return {'results':results,'documents':len(self.documents),'passages':len(self.passages),
                'notice':'Draft structural tags; compare context and verify subsequent treatment. No case outcomes inferred.'}

    def context(self, passage_id):
        passage=self.by_passage.get(passage_id)
        if passage is None:
            raise KeyError('Passage not found.')
        doc=self.by_document[passage['document_id']]
        return {'passage':public(tag(passage)),
                'before':doc['text'][max(0,passage['start']-900):passage['start']],
                'after':doc['text'][passage['end']:passage['end']+900],
                'citation':doc.get('citation',''),'date':doc.get('date',''),
                'source_url':doc['source_url'],'ocr_warning':doc.get('ocr_warning',False)}

    def on_point(self, text, circuit, signals=(), limit=8):
        """opinions for a fact pattern, and for each intent signal the case law courts use on it"""
        def card(r):
            d=self.by_document[r['id']]; p=r['passage']; by=r['cited_for'] and self.by_document[r['cited_for']['by']]
            return {'id':d['id'],'name':d['name'],'citation':d.get('citation',''),'date':d.get('date',''),'circuit':d['circuit'],'same_circuit':d['circuit']==circuit,
                    'source_url':d['source_url'],'score':r['score'],'passage':{'id':p['id'],'text':p['text']} if p else None,
                    'cited_for':{'text':tidy(r['cited_for']['text']),'by':by['name'],'source_url':by['source_url']} if by else None}
        out={'opinions':[card(r) for r in self.opinions.rank(text[:12000],limit=limit)],'by_signal':{}}
        for s in signals:
            quotes=' '.join(b['quote'] for b in s['bindings'].values()) or (s.get('semantic_match') or {}).get('text','')
            out['by_signal'][s['id']]=[card(r) for r in self.opinions.rank(f"{s['label']}. {s['description']} {quotes}",limit=3)]
        out['notice']='Ranked by wording and by what later opinions cite each case for. Check the opinion and its later treatment before citing.'
        return out
