import json
from backend import advanced, engine

def test_baseline():
    p=advanced.predict('Payment of invoices is due within 30 days.')
    assert p['label'] in set(advanced.baseline().classes_)
    assert 0<=p['score']<=1
    assert 'synthetic' in p['model']

def test_local_rag_citations(monkeypatch):
    monkeypatch.setenv('OLLAMA_MODEL','test-model')
    class Response:
        def raise_for_status(self): pass
        def json(self): return {'message':{'content':json.dumps({'answer':'Review the source [1].','citations':[1]})}}
    monkeypatch.setattr(advanced.httpx,'post',lambda *a,**kw:Response())
    assert advanced.local_rag('question',[{'text':'example'}])=='Review the source [1].'
    class Bad(Response):
        def json(self): return {'message':{'content':json.dumps({'answer':'Unsupported [9].','citations':[9]})}}
    monkeypatch.setattr(advanced.httpx,'post',lambda *a,**kw:Bad())
    assert advanced.local_rag('question',[{'text':'example'}]) is None

def test_dense_fallback(monkeypatch):
    monkeypatch.setenv('ENABLE_DENSE','1')
    def fail(): raise RuntimeError('missing model')
    monkeypatch.setattr(engine,'dense_model',fail)
    docs,method=engine.retrieve('W-8BEN tax','US')
    assert docs and 'TF-IDF' in method

