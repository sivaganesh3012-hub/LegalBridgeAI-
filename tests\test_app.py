from fastapi.testclient import TestClient
from backend.main import app
from backend.engine import ROOT
from docx import Document
from io import BytesIO
from reportlab.pdfgen import canvas
client=TestClient(app)
def auth(email):
    assert client.post('/api/v1/auth/register',json={'name':'Test User','email':email,'password':'Testpass123','role':'freelancer'}).status_code==201
    r=client.post('/api/v1/auth/login',json={'email':email,'password':'Testpass123'}); assert r.status_code==200
    return {'Authorization':'Bearer '+r.json()['access_token']}
def test_workflow():
    h=auth('one@example.test'); h2=auth('two@example.test')
    assert client.get('/').status_code==200
    assert client.get('/api/v1/dashboard').status_code==401
    r=client.post('/api/v1/contracts/demo',headers=h); assert r.status_code==200,r.text
    d=r.json(); ident=d['id']; assert d['level']=='High' and any(f['type']=='Unlimited liability' for f in d['findings'])
    assert client.get('/api/v1/contracts/'+ident,headers=h2).status_code==404
    assert client.get('/api/v1/contracts/'+ident+'/report',headers=h).content.startswith(b'%PDF')
    assert client.get('/api/v1/dashboard',headers=h).json()['total']==1
    r=client.post('/api/v1/contracts/analyze',headers=h,files={'file':('test.docx',(ROOT/'samples/sample_contract.docx').read_bytes())});assert r.status_code==200,r.text
    pdf=BytesIO(); page=canvas.Canvas(pdf);page.drawString(50,750,'The contractor accepts unlimited liability.');page.save();b=pdf.getvalue()
    assert client.post('/api/v1/contracts/analyze',headers=h,files={'file':('test.pdf',b)}).status_code==200
    assert client.post('/api/v1/contracts/analyze',headers=h,files={'file':('bad.pdf',b'not pdf')}).status_code==422
    a=client.post('/api/v1/chat/ask',headers=h,json={'question':'What is W-8BEN?','country':'US'}).json();assert any(s['id']=='us-w8' for s in a['sources'])
    a=client.post('/api/v1/chat/ask',headers=h,json={'question':'zzzzzzzzzz','country':'US'}).json();assert not a['sources']
    r=client.post('/api/v1/compliance/check',headers=h,json={'country':'EU','entity':'freelancer','personal_data':'yes'});assert r.status_code==200 and any(x['source']['id']=='eu-processor' for x in r.json()['checks'])
    data={'kind':'NDA','provider':'A Company','client':'B Company','scope':'Demo project','format':'docx'}
    r=client.post('/api/v1/documents/generate',headers=h,json=data);assert r.status_code==200;assert Document(BytesIO(r.content)).paragraphs[0].text=='NDA'
    data['format']='pdf'; assert client.post('/api/v1/documents/generate',headers=h,json=data).content.startswith(b'%PDF')
    assert client.post('/api/v1/translate',headers=h,json={'text':'Hello','language':'tam_Taml'}).status_code==503
    assert client.delete('/api/v1/contracts/'+ident,headers=h).status_code==200
    assert client.get('/api/v1/contracts/'+ident,headers=h).status_code==404
    assert client.delete('/api/v1/users/me',headers=h).status_code==200
    assert client.get('/api/v1/dashboard',headers=h).status_code==401

