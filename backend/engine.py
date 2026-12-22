import io, re, json, math, os, zipfile
from pathlib import Path
from collections import Counter
from functools import lru_cache
import numpy as np
from pypdf import PdfReader
from docx import Document
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import networkx as nx
from . import advanced
ROOT=Path(__file__).resolve().parents[1]
DISCLAIMER='Educational legal information only; not professional legal or tax advice. Seek qualified review before acting.'
SOURCES=json.loads((ROOT/'data/knowledge.json').read_text(encoding='utf-8'))
CATEGORIES={'Payment':r'payment|invoice|fees?|compensation|remuneration','IP ownership':r'intellectual property|copyright|source code|work product|assignment|assigns?','Confidentiality':r'confidential|non.disclosure|\bnda\b','Liability':r'liabilit|damages|indemnif','Termination':r'terminat|cancel','Governing law':r'governing law|governed by|laws of','Dispute resolution':r'dispute|arbitrat|jurisdiction|courts?','Privacy':r'personal data|data protection|gdpr|privacy','Tax':r'\btax\b|\bgst\b|withholding','Scope':r'deliverable|scope|services|milestone'}
RULES=[('Unlimited liability',25,r'unlimited liability|liability.{0,35}(?:unlimited|without limit|uncapped)|without limit.{0,25}liability','Negotiate a reasonable liability cap and exceptions.'),('Broad IP assignment',20,r'(?:\b(?:all|any)\b.{0,35}(?:intellectual property|copyright|rights|source code)|assigns? all rights)','Clarify deliverables, background IP and timing of transfer.'),('Unilateral termination',15,r'client (?:may|can) terminate.{0,45}(?:at any time|without notice|without cause)','Review mutual notice, cure period and payment for completed work.'),('Unclear payment timing',15,r'payment.{0,40}(?:at.{0,15}discretion|when convenient|when approved)','Agree on an objective invoice due date and acceptance procedure.')]
MISSING={'Payment':('Missing payment provision',15,'Add amount, currency and due date.'),'Governing law':('Missing governing-law provision',10,'Confirm governing law with counsel.'),'Dispute resolution':('Missing dispute-resolution provision',10,'Agree on forum and process.'),'IP ownership':('Missing IP provision',10,'Clarify ownership and licence scope.'),'Confidentiality':('Missing confidentiality provision',5,'Check whether confidentiality terms are needed.')}
def extract(filename, blob):
    ext=Path(filename).suffix.lower(); pages=[]; warnings=[]
    if ext=='.pdf':
        if not blob.startswith(b'%PDF-'): raise ValueError('Invalid PDF signature.')
        d=PdfReader(io.BytesIO(blob))
        if d.is_encrypted: raise ValueError('Password-protected PDF is not supported.')
        if len(d.pages)>50: raise ValueError('Maximum 50 pages per contract.')
        for i,p in enumerate(d.pages):
            text=p.extract_text() or ''
            if len(text.strip())<20:
                try:
                    if os.getenv('ENABLE_OCR')!='1': raise RuntimeError()
                    import pymupdf as fitz
                    with fitz.open(stream=blob,filetype='pdf') as native:
                        page = native[i]
                        tp = page.get_textpage_ocr(language='eng', dpi=150, full=True)
                        text = page.get_text(textpage=tp)
                except Exception: warnings.append(f'Page {i+1}: little readable text; OCR requires Tesseract and an available PyMuPDF runtime.')
            pages.append((i+1,text))
    elif ext=='.docx':
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            if len(z.infolist())>1000 or sum(x.file_size for x in z.infolist())>50_000_000 or 'word/document.xml' not in z.namelist(): raise ValueError('Invalid or oversized DOCX archive.')
        d=Document(io.BytesIO(blob)); parts=[p.text for p in d.paragraphs]; parts += [' | '.join(c.text for c in r.cells) for t in d.tables for r in t.rows]; pages=[(None,'\n'.join(parts))]; warnings.append('DOCX page numbers are not stable; clause positions are used.')
    else: raise ValueError('Upload PDF or DOCX only.')
    if not any(t.strip() for _,t in pages): raise ValueError('No readable text found. Enable OCR or upload a text-based contract.')
    if sum(len(t) for _,t in pages)>150000: raise ValueError('Extracted text exceeds 150,000 characters.')
    return pages,warnings

@lru_cache(maxsize=1)
def legalbert_pipeline():
    from transformers import pipeline
    model = os.environ["LEGALBERT_MODEL"]
    subfolder = os.getenv("LEGALBERT_SUBFOLDER", "").strip()
    if subfolder:
        from huggingface_hub import snapshot_download
        snapshot = Path(snapshot_download(model, local_dir=ROOT / "models" / model, allow_patterns=[f"{subfolder}/*"]))
        model = str(snapshot / subfolder)
    return pipeline("text-classification", model=model, tokenizer=model)

def classify(text):
    matches=[k for k,v in CATEGORIES.items() if re.search(v,text,re.I)]
    return matches or ['Other']

def modality(text):
    if re.search(r'\b(?:shall not|must not|may not|prohibited)\b',text,re.I): return 'Prohibition'
    if re.search(r'\b(?:shall|must|required to)\b',text,re.I): return 'Obligation'
    if re.search(r'\b(?:may|permitted to|entitled to)\b',text,re.I): return 'Permission'
    return 'Other'
def level(n): return 'High' if n>=60 else 'Medium' if n>=30 else 'Low'
def segment(text):
    # Preserve numbered headings with their body; do not split company abbreviations.
    if len(re.findall(r'(?m)^\s*\d+[.)]\s+',text))>=2:
        return re.split(r'\n(?=\s*\d+[.)]\s+)',text)
    protected=re.sub(r'\b(?:Inc|Ltd|Pvt|Dr|Mr|Ms|e\.g)\.',lambda m:m.group(0).replace('.', '<DOT>'),text)
    return [p.replace('<DOT>','.') for p in re.split(r'\n\s*\n|(?<=[.!?])\s+(?=[A-Z])',protected)]

def analyze(pages, warnings=None):
    clauses=[]; found=[]; alltypes=set(); raw='\n'.join(t for _,t in pages)
    for page,text in pages:
        # Split at explicit numbered headings, paragraph boundaries and sentence ends.
        pieces=segment(text)
        for p in pieces:
            p=' '.join(p.split());
            if len(p)<8: continue
            cats=classify(p); alltypes.update(cats); risks=[]
            for name,w,pattern,tip in RULES:
                match=re.search(pattern,p,re.I)
                negated=bool(match and re.search(r'\b(?:not|no|never|excludes?)\s+(?:accept\s+|have\s+|be\s+|any\s+|subject to\s+){0,2}$',p[max(0,match.start()-45):match.start()],re.I))
                if match and not negated:
                    risks.append({'type':name,'weight':w,'recommendation':tip})
            sc=min(100,sum(x['weight'] for x in risks)*3)
            prediction=advanced.predict(p)
            if os.getenv('LEGALBERT_MODEL'):
                try:
                    prediction={**legalbert_pipeline()(p,truncation=True,max_length=256)[0],"model":"Fine-tuned LegalBERT"}
                except Exception:
                    if "Configured LegalBERT unavailable; using synthetic baseline." not in (warnings or []):
                        warnings=(warnings or [])+["Configured LegalBERT unavailable; using synthetic baseline."]
            clause={'ml_prediction':prediction,'id':len(clauses)+1,'page':page,'text':p,'types':cats,'modality':modality(p),'score':sc,'level':level(sc),'findings':risks}
            clauses.append(clause)
            for x in risks: found.append({**x,'clause_id':clause['id'],'page':page,'evidence':p})
    for cat,(name,w,tip) in MISSING.items():
        if cat not in alltypes: found.append({'type':name,'weight':w,'recommendation':tip,'clause_id':None,'page':None,'evidence':'Not detected in extracted text; verify manually.'})
    unique={f['type']:f['weight'] for f in found}; score=min(100,sum(unique.values())); risk=level(score)
    if 'Unlimited liability' in unique: risk='High'
    entity_text=re.sub(r'(?m)^\s*\d+[.)]\s+[A-Za-z ]{2,30}\.\s*','',raw)
    organizations=re.findall(r'\b[A-Z][\w&-]*(?:[ ]+[A-Z][\w&.-]*){0,5}[ ]+(?:Inc\.|LLC|Ltd\.|Limited|Pvt\. Ltd\.)',entity_text)[:25]
    entities={'parties':organizations, 'countries':sorted(set(m.group(0) for m in re.finditer(r'\b(?:India|United States|USA|Germany|France|United Kingdom|EU)\b',raw,re.I))), 'amounts':re.findall(r'(?:USD|EUR|INR|\$|€|₹)\s*\d[\d,.]*',raw)[:25], 'dates':re.findall(r'\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4})\b',raw,re.I)[:25], 'organizations':organizations}
    detected=set(entities['countries']); jurisdictions=[]
    for code,terms in [('IN',{'india'}),('US',{'united states','usa'}),('EU',{'eu','germany','france'})]:
        if {x.lower() for x in detected}&terms: jurisdictions.append(code)
    sources=[x for x in SOURCES if x['id'] in ('in-contract','in-ip')]
    return {'sources':sources,'jurisdictions':jurisdictions,'score':score,'level':risk,'clauses':clauses,'findings':found,'entities':entities,'warnings':warnings or [],'method':'Rule-based heuristic screening v1; not a probability. No accuracy validation on real labeled contracts. Low means few detected patterns, not safe.','disclaimer':DISCLAIMER}

def tokens(t): return re.findall(r'[a-z0-9]+',t.lower())
DOCS=[s['title']+' '+s['text']+' '+s['keywords'] for s in SOURCES]
TF=TfidfVectorizer(ngram_range=(1,2),sublinear_tf=True).fit(DOCS); MATRIX=TF.transform(DOCS)
TOK=[tokens(d) for d in DOCS]; AVG=sum(map(len,TOK))/len(TOK)
@lru_cache(maxsize=1)
def dense_model():
    # Lightweight latent semantic analysis: dense vectors derived from the
    # existing TF-IDF knowledge base. This needs no downloaded model or API key.
    from sklearn.decomposition import TruncatedSVD
    from sklearn.preprocessing import normalize
    class LocalDenseEncoder:
        def __init__(self, vectorizer, reducer):
            self.vectorizer=vectorizer; self.reducer=reducer
        def encode(self, texts, normalize_embeddings=True):
            vectors=self.reducer.transform(self.vectorizer.transform(texts))
            return normalize(vectors) if normalize_embeddings else vectors
    components=max(1,min(128,len(DOCS)-1,len(TF.vocabulary_)-1))
    reducer=TruncatedSVD(n_components=components,n_iter=5,random_state=42)
    reducer.fit(MATRIX)
    model=LocalDenseEncoder(TF,reducer)
    vec=np.asarray(model.encode(DOCS),dtype='float32')
    return model,vec,'NumPy dense LSA'
def retrieve(question,country='ALL'):
    allowed=[i for i,s in enumerate(SOURCES) if country=='ALL' or s['country'] in ('IN',country)]
    q=tokens(question); bm=[]
    for i in allowed:
        c=Counter(TOK[i]); score=0
        for w in set(q):
            df=sum(w in d for d in TOK); idf=math.log(1+(len(TOK)-df+.5)/(df+.5)); f=c[w]; score+=idf*f*2.2/(f+1.2*(.25+.75*len(TOK[i])/AVG)) if f else 0
        bm.append((i,score))
    dense=False
    if os.getenv('ENABLE_DENSE')=='1':
        try:
            model,index,backend=dense_model(); query=np.asarray(model.encode([question],normalize_embeddings=True),dtype='float32')
            if backend=='FAISS':
                distances,indices=index.search(query,len(DOCS)); sim=np.zeros(len(DOCS)); sim[indices[0]]=distances[0]
            else: sim=(query@index.T)[0]
            dense=True
        except Exception: pass
    if not dense:
        query=TF.transform([question])
        sim=cosine_similarity(query,MATRIX)[0]
        method='BM25 + TF-IDF cosine + RRF (local baseline)'
    if dense: method=f'BM25 + {backend} + RRF'
    a=[i for i,v in sorted(bm,key=lambda x:-x[1]) if v>0]; b=[i for i in sorted(allowed,key=lambda i:-sim[i]) if sim[i]>(.25 if dense else .04)]
    rank={i:sum(1/(60+lst.index(i)+1) for lst in (a,b) if i in lst) for i in set(a+b)}
    return [SOURCES[i] for i in sorted(rank,key=lambda i:(-rank[i],i))[:3]],method

def answer(question,country,*,allow_gemini=False):
    docs,method=retrieve(question,country)
    if not docs: return {'answer':'The small local knowledge base does not contain enough relevant evidence. Rephrase or consult a professional.','sources':[],'method':method,'disclaimer':DISCLAIMER}
    # Deliberately extractive fallback, no ungrounded LLM output.
    generated=advanced.local_rag(question,docs)
    if generated: return {'answer':generated,'sources':docs,'method':method+' + local Ollama LLM (citation IDs checked; claims require review)','disclaimer':DISCLAIMER}
    if allow_gemini and advanced.gemini_configured():
        generated=advanced.hosted_rag(question,docs,gemini=True)
        if generated: return {'answer':generated,'sources':docs,'method':method+' + Gemini (citation IDs checked; claims require review)','disclaimer':DISCLAIMER}
    generated=advanced.hosted_rag(question,docs)
    if generated: return {'answer':generated,'sources':docs,'method':method+' + hosted Hugging Face LLM (citation IDs checked; claims require review)','disclaimer':DISCLAIMER}
    text='Relevant source summaries:\n\n'+'\n\n'.join(f'[{i+1}] {d["text"]}' for i,d in enumerate(docs))
    return {'answer':text,'sources':docs,'method':method,'disclaimer':DISCLAIMER}

def compliance(country,entity,personal_data,provider_country="IN"):
    graph=nx.DiGraph(); graph.add_edge('engagement',provider_country); graph.add_edge('engagement',country)
    ids=['in-gst','in-tax','in-contract','in-ip'] if provider_country=='IN' else []
    if country=='US' and provider_country=='IN': ids+=['us-w8e' if entity=='startup' else 'us-w8','us-515']
    if personal_data!='no': ids+=(['in-privacy'] if 'IN' in (provider_country,country) else [])+(['eu-scope','eu-processor','eu-transfer'] if 'EU' in (provider_country,country) else [])
    selected=[s for s in SOURCES if s['id'] in ids]
    for s in selected: graph.add_edge(s['country'],s['id'])
    return {'checks':[{'title':s['title'],'status':'Needs review','explanation':s['text'],'source':s} for s in selected if nx.has_path(graph,'engagement',s['id'])], 'graph':{'nodes':list(graph.nodes),'edges':list(graph.edges)},'disclaimer':DISCLAIMER}

