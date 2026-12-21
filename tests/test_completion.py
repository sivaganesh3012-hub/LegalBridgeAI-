from fastapi.testclient import TestClient
from backend.main import app, db
from backend import engine
import secrets

client=TestClient(app)

def account():
    email=secrets.token_hex(8)+'@example.test'
    assert client.post('/api/v1/auth/register',json={'name':'Review User','email':email,'password':'ReviewPass123'}).status_code==201
    token=client.post('/api/v1/auth/login',json={'email':email,'password':'ReviewPass123'}).json()['access_token']
    return {'Authorization':'Bearer '+token}

def test_saved_checklist_and_isolation():
    h=account(); other=account()
    assert client.get('/api/v1/compliance/saved',headers=h).json() is None
    result=client.post('/api/v1/compliance/check',headers=h,json={'country':'EU','entity':'freelancer','personal_data':'yes'}).json()
    key=result['checks'][0]['source']['id']
    assert client.patch('/api/v1/compliance/saved',headers=h,json={'completed':[key]}).json()['completed']==[key]
    assert client.get('/api/v1/compliance/saved',headers=h).json()['completed']==[key]
    assert client.get('/api/v1/compliance/saved',headers=other).json() is None
    assert client.patch('/api/v1/compliance/saved',headers=h,json={'completed':['invented']}).status_code==422
    assert any(x['action']=='Checklist progress saved' for x in client.get('/api/v1/audit',headers=h).json())

def test_context_and_encrypted_storage():
    h=account(); other=account()
    result=client.post('/api/v1/contracts/demo',headers=h).json()
    body={'question':'What are the payment terms?','country':'US','contract_id':result['id']}
    answer=client.post('/api/v1/chat/ask',headers=h,json=body).json()
    assert any('Payment' in c['text'] for c in answer['contract_clauses'])
    assert client.post('/api/v1/chat/ask',headers=other,json=body).status_code==404
    with db() as c:
        payload=c.execute('SELECT payload FROM contracts WHERE id=?',(result['id'],)).fetchone()[0]
        assert b'ABC Technologies' not in payload
        c.execute('UPDATE contracts SET expires=0 WHERE id=?',(result['id'],))
    assert client.get('/api/v1/contracts/'+result['id'],headers=h).status_code==404

def test_negated_risk_and_jurisdictions():
    d=engine.analyze([(1,'The contractor shall not accept unlimited liability. India and Germany are involved.')])
    assert not any(f['type']=='Unlimited liability' for f in d['findings'])
    assert d['jurisdictions']==['IN','EU']
    d=engine.analyze([(1,'The contractor accepts unlimited liability.')])
    assert any(f['type']=='Unlimited liability' for f in d['findings'])

def test_whitespace_name():
    assert client.post('/api/v1/auth/register',json={'name':'  ','email':'blank@example.test','password':'ReviewPass123'}).status_code==422

def test_segmentation_and_broad_ip_boundaries():
    d=engine.analyze([(1,'1. Parties. ABC Inc. engages Dev Ltd.\n2. Scope. The contractor shall deliver source code.\n3. Liability. The contractor accepts unlimited liability.')])
    assert len(d['clauses'])==3
    assert not any(f['type']=='Broad IP assignment' for f in d['findings'])
    assert 'ABC Inc.' in d['entities']['organizations']

def test_logout_revokes_session():
    h=account()
    assert client.post('/api/v1/auth/logout',headers=h).status_code==200
    assert client.get('/api/v1/users/me',headers=h).status_code==401

def test_self_hosted_api_docs():
    r=client.get('/docs')
    assert r.status_code==200 and '/assets/api-docs.js' in r.text
    assert 'cdn.jsdelivr' not in r.text
    assert client.get('/assets/vendor/swagger-ui-bundle.js').status_code==200

