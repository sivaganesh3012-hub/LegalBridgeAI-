import os, io, json, sqlite3, secrets, time, re, asyncio
from pathlib import Path
from contextlib import contextmanager, asynccontextmanager
from datetime import datetime, timezone
from functools import lru_cache
from fastapi import FastAPI, HTTPException, UploadFile, File, Depends, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse, HTMLResponse
from pydantic import BaseModel, Field
from typing import Literal
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet
import jwt
from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from xml.sax.saxutils import escape
from . import engine
ROOT=engine.ROOT; PRIVATE=Path(os.getenv('LEGALBRIDGE_PRIVATE',str(ROOT/'private'))); PRIVATE.mkdir(parents=True,exist_ok=True)
def secret_file(name,create):
    p=PRIVATE/name
    if not p.exists():
        try:
            with p.open('xb') as f: f.write(create())
            try: p.chmod(0o600)
            except OSError: pass
        except FileExistsError: pass
    return p.read_bytes()
KEY=os.getenv('JWT_SECRET') or secret_file('jwt.key',lambda:secrets.token_hex(32).encode()).decode()
CIPHER=Fernet(os.getenv('DATA_KEY','').encode() or secret_file('data.key',Fernet.generate_key)); PH=PasswordHasher()
DUMMY=PH.hash(secrets.token_hex(16)); DB=PRIVATE/'legalbridge.db'
@contextmanager
def db():
    con=sqlite3.connect(DB,timeout=15); con.row_factory=sqlite3.Row; con.execute('PRAGMA foreign_keys=ON')
    try:
        yield con; con.commit()
    except Exception: con.rollback(); raise
    finally: con.close()
with db() as c:
    c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL,created INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS contracts(id TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, payload BLOB NOT NULL,created INTEGER NOT NULL,expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS generated(id TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,created INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS sessions(jti TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,action TEXT NOT NULL,resource TEXT NOT NULL,created INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS checklists(user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,payload BLOB NOT NULL);
    CREATE INDEX IF NOT EXISTS contract_owner ON contracts(user_id,expires);''')
def audit(uid,action,resource=''):
    with db() as c: c.execute('INSERT INTO audit(user_id,action,resource,created) VALUES(?,?,?,?)',(uid,action,resource,int(time.time())))

def purge(c):
    c.execute('DELETE FROM contracts WHERE expires<=?',(int(time.time()),))
    c.execute('DELETE FROM sessions WHERE expires<=?',(int(time.time()),))
def seal(d): return CIPHER.encrypt(json.dumps(d,ensure_ascii=False).encode())
def unseal(d): return json.loads(CIPHER.decrypt(d))
@asynccontextmanager
async def lifespan(app):
    async def cleanup():
        while True:
            with db() as c: purge(c)
            await asyncio.sleep(60)
    task=asyncio.create_task(cleanup())
    try: yield
    finally:
        task.cancel()
        try: await task
        except asyncio.CancelledError: pass

app=FastAPI(title='LegalBridge AI',version='3.0.0',lifespan=lifespan,docs_url=None,redoc_url=None); bearer=HTTPBearer(auto_error=False)
@app.middleware('http')
async def headers(req,call_next):
    r=await call_next(req); r.headers['X-Content-Type-Options']='nosniff'; r.headers['Referrer-Policy']='no-referrer'; r.headers['X-Frame-Options']='DENY'; r.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'";
    if req.url.path.startswith('/api/'): r.headers['Cache-Control']='no-store'
    return r
def user(auth:HTTPAuthorizationCredentials|None=Depends(bearer)):
    try:
        if not auth: raise ValueError()
        claims=jwt.decode(auth.credentials,KEY,algorithms=['HS256'],options={'require':['exp','sub','jti']}); uid=int(claims['sub'])
        with db() as c:
            row=c.execute('SELECT u.id,u.name,u.email,u.role FROM users u JOIN sessions s ON s.user_id=u.id WHERE u.id=? AND s.jti=? AND s.expires>?',(uid,claims['jti'],int(time.time()))).fetchone()
        if not row: raise ValueError()
        return dict(row)
    except (jwt.PyJWTError,ValueError,TypeError): raise HTTPException(401,'Sign in again.')
class Register(BaseModel):
    name:str=Field(min_length=2,max_length=80); email:str=Field(max_length=160); password:str=Field(min_length=8,max_length=128); role:Literal['freelancer','startup']='freelancer'
class Login(BaseModel):
    email:str=Field(max_length=160); password:str=Field(max_length=128)
class Ask(BaseModel):
    contract_id:str|None=Field(default=None,max_length=48)
    question:str=Field(min_length=3,max_length=1000); country:Literal['ALL','US','EU','IN']='ALL'
class Check(BaseModel):
    country:Literal['US','EU','IN']; entity:Literal['freelancer','startup']; personal_data:Literal['yes','no','unknown']='unknown'
    provider_country: Literal['IN','US','EU','OTHER'] = 'IN'
    tax_residency: str = Field(default='', max_length=100)
    service_location: str = Field(default='', max_length=100)
    transaction_details: str = Field(default='', max_length=400)
    governing_law: str = Field(default='', max_length=250)

class Translate(BaseModel):
    text:str=Field(min_length=1,max_length=10000); language:Literal['tam_Taml','hin_Deva','deu_Latn','fra_Latn']
class Generate(BaseModel):
    kind:Literal['NDA','Freelance Agreement','Service Agreement']; provider:str=Field(min_length=2,max_length=120); client:str=Field(min_length=2,max_length=120); scope:str=Field(min_length=3,max_length=1000); payment:str=Field(default='To be agreed',max_length=200); governing_law:str=Field(default='To be reviewed',max_length=120); format:Literal['pdf','docx']='docx'
@app.get('/api/v1/health')
def health(): return {'status':'ok','name':'LegalBridge AI','translation_enabled':os.getenv('ENABLE_TRANSLATION')=='1' or bool(os.getenv('DEEPL_API_KEY','').strip()),'dense_enabled':os.getenv('ENABLE_DENSE')=='1','legalbert_configured':bool(os.getenv('LEGALBERT_MODEL')),'llm_configured':bool(os.getenv('OLLAMA_MODEL')),'ocr_enabled':os.getenv('ENABLE_OCR')=='1','baseline_enabled':True}
@app.get('/api/v1/models')
def models(u=Depends(user)):
    return {'baseline':'Active: synthetic-data TF-IDF classifier','risk':'Active: explainable rules, not validated prediction','legalbert':'Configured; actual inference checked during analysis' if os.getenv('LEGALBERT_MODEL') else 'Requires trained checkpoint','dense':'Configured; falls back if unavailable' if os.getenv('ENABLE_DENSE')=='1' else 'TF-IDF fallback active','llm':'Configured; falls back if unavailable' if os.getenv('OLLAMA_MODEL') else 'Extractive answer mode','translation':'DeepL API configured' if os.getenv('DEEPL_API_KEY','').strip() else 'Configured; model loads on first use' if os.getenv('ENABLE_TRANSLATION')=='1' else 'Requires NLLB model download','ocr':'Configured; Tesseract required' if os.getenv('ENABLE_OCR')=='1' else 'Disabled'}
@app.post('/api/v1/auth/register',status_code=201)
def register(v:Register):
    if len(v.name.strip())<2: raise HTTPException(422,'Enter your name.')
    email=v.email.strip().lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email): raise HTTPException(422,'Enter a valid email.')
    try:
        with db() as c: c.execute('INSERT INTO users(name,email,password_hash,role,created) VALUES(?,?,?,?,?)',(v.name.strip(),email,PH.hash(v.password),v.role,int(time.time())))
    except sqlite3.IntegrityError: raise HTTPException(409,'An account already exists for that email.')
    return {'message':'Account created. Please sign in.'}
@app.post('/api/v1/auth/login')
def login(v:Login):
    with db() as c: row=c.execute('SELECT * FROM users WHERE email=?',(v.email.strip().lower(),)).fetchone()
    try: ok=PH.verify(row['password_hash'] if row else DUMMY,v.password)
    except VerificationError: ok=False
    if not row or not ok: raise HTTPException(401,'Invalid email or password.')
    jti=secrets.token_hex(24); expires=int(time.time())+1800
    with db() as c: c.execute('INSERT INTO sessions VALUES(?,?,?)',(jti,row['id'],expires))
    audit(row['id'],'Signed in')
    return {'access_token':jwt.encode({'sub':str(row['id']),'exp':expires,'iat':int(time.time()),'jti':jti},KEY,algorithm='HS256'),'token_type':'bearer'}
@app.post('/api/v1/auth/logout')
def signout(auth:HTTPAuthorizationCredentials=Depends(bearer),u=Depends(user)):
    claims=jwt.decode(auth.credentials,KEY,algorithms=['HS256'])
    with db() as c: c.execute('DELETE FROM sessions WHERE jti=?',(claims['jti'],))
    audit(u['id'],'Signed out')
    return {'message':'Signed out.'}

@app.get('/api/v1/users/me')
def me(u=Depends(user)): return u
@app.delete('/api/v1/users/me')
def delete_account(u=Depends(user)):
    with db() as c: c.execute('DELETE FROM users WHERE id=?',(u['id'],))
    return {'message':'Account and associated records deleted.'}
@app.post('/api/v1/contracts/analyze')
async def analyze_upload(file:UploadFile=File(...),u=Depends(user)):
    blob=await file.read(10*1024*1024+1); await file.close()
    if len(blob)>10*1024*1024: raise HTTPException(413,'Maximum upload is 10 MB.')
    from starlette.concurrency import run_in_threadpool
    try:
        pages,warnings=await run_in_threadpool(engine.extract,file.filename or '',blob); result=await run_in_threadpool(engine.analyze,pages,warnings)
    except Exception as e: raise HTTPException(422,str(e) if isinstance(e,ValueError) else 'Cannot read this document. Check its file format.')
    ident=secrets.token_hex(12); now=int(time.time()); result.update(id=ident,filename=Path(file.filename or 'contract').name,created=now,expires=now+86400)
    with db() as c: purge(c); c.execute('INSERT INTO contracts VALUES(?,?,?,?,?)',(ident,u['id'],seal(result),now,now+86400))
    audit(u['id'],'Contract analyzed',ident)
    return result
@app.post('/api/v1/contracts/demo')
def demo(u=Depends(user)):
    text=(ROOT/'samples'/'sample_contract.txt').read_text(); result=engine.analyze([(1,text)]); now=int(time.time()); ident=secrets.token_hex(12); result.update(id=ident,filename='Sample freelance agreement',created=now,expires=now+86400)
    with db() as c: purge(c); c.execute('INSERT INTO contracts VALUES(?,?,?,?,?)',(ident,u['id'],seal(result),now,now+86400))
    audit(u['id'],'Sample analyzed',ident)
    return result
@app.get('/api/v1/contracts')
def contracts(u=Depends(user)):
    with db() as c: purge(c); rows=c.execute('SELECT payload FROM contracts WHERE user_id=? ORDER BY created DESC',(u['id'],)).fetchall()
    return [{k:d[k] for k in ('id','filename','score','level','created','expires')} for d in map(lambda r:unseal(r['payload']),rows)]
def owned(ident,u):
    with db() as c: purge(c); r=c.execute('SELECT payload FROM contracts WHERE id=? AND user_id=?',(ident,u['id'])).fetchone()
    if not r: raise HTTPException(404,'Contract not found or expired.')
    return unseal(r['payload'])
@app.get('/api/v1/contracts/{ident}')
def contract(ident:str,u=Depends(user)): return owned(ident,u)
@app.delete('/api/v1/contracts/{ident}')
def delete_contract(ident:str,u=Depends(user)):
    with db() as c:
        if not c.execute('DELETE FROM contracts WHERE id=? AND user_id=?',(ident,u['id'])).rowcount: raise HTTPException(404,'Contract not found.')
    audit(u['id'],'Contract deleted',ident)
    return {'message':'Deleted.'}
@app.get('/api/v1/dashboard')
def dashboard(u=Depends(user)):
    rows=contracts(u)
    with db() as c: n=c.execute('SELECT count(*) FROM generated WHERE user_id=?',(u['id'],)).fetchone()[0]
    return {'total':len(rows),'high':sum(r['level']=='High' for r in rows),'medium':sum(r['level']=='Medium' for r in rows),'low':sum(r['level']=='Low' for r in rows),'generated':n,'recent':rows[:5]}
@app.post('/api/v1/chat/ask')
def ask(v:Ask,u=Depends(user)):
    result=engine.answer(v.question,v.country)
    if v.contract_id:
        d=owned(v.contract_id,u)
        q=[t for t in engine.tokens(v.question) if t not in {'what','are','the','is','a','an','of','in','on','to','my','this','that','and','for','how','should','i','do','does','can','it','terms','contract'}]; ranked=sorted(d['clauses'],key=lambda c:sum(t in engine.tokens(c['text']) for t in q),reverse=True)
        relevant=[c for c in ranked if set(q)&set(engine.tokens(c['text']))][:3]
        result['contract_clauses']=[{'id':c['id'],'text':c['text'],'types':c['types'],'findings':c['findings']} for c in relevant]
    audit(u['id'],'Assistant query')
    return result
@app.post('/api/v1/compliance/check')
def check(v:Check,u=Depends(user)):
    result=engine.compliance(v.country,v.entity,v.personal_data,v.provider_country)
    result.update(details=v.model_dump(),completed=[])
    with db() as c: c.execute('INSERT OR REPLACE INTO checklists VALUES(?,?)',(u['id'],seal(result)))
    audit(u['id'],'Checklist generated')
    return result

class ChecklistUpdate(BaseModel):
    completed:list[str]=Field(max_length=30)

@app.get('/api/v1/compliance/saved')
def saved_checklist(u=Depends(user)):
    with db() as c: row=c.execute('SELECT payload FROM checklists WHERE user_id=?',(u['id'],)).fetchone()
    return unseal(row['payload']) if row else None

@app.patch('/api/v1/compliance/saved')
def update_checklist(v:ChecklistUpdate,u=Depends(user)):
    with db() as c:
        row=c.execute('SELECT payload FROM checklists WHERE user_id=?',(u['id'],)).fetchone()
        if not row: raise HTTPException(404,'Generate a checklist first.')
        result=unseal(row['payload']); allowed={x['source']['id'] for x in result['checks']}
        if not set(v.completed)<=allowed: raise HTTPException(422,'Unknown checklist item.')
        result['completed']=sorted(set(v.completed)); c.execute('UPDATE checklists SET payload=? WHERE user_id=?',(seal(result),u['id']))
    audit(u['id'],'Checklist progress saved')
    return result

@app.get('/api/v1/audit')
def audit_log(u=Depends(user)):
    with db() as c: rows=c.execute('SELECT action,resource,created FROM audit WHERE user_id=? ORDER BY id DESC LIMIT 100',(u['id'],)).fetchall()
    return [dict(r) for r in rows]
@lru_cache(maxsize=1)
def translator():
    from transformers import AutoTokenizer,AutoModelForSeq2SeqLM
    local=ROOT/'models'/'nllb'
    name=os.getenv('TRANSLATION_MODEL') or (str(local) if (local/'config.json').exists() else 'facebook/nllb-200-distilled-600M')
    return AutoTokenizer.from_pretrained(name,src_lang='eng_Latn'),AutoModelForSeq2SeqLM.from_pretrained(name,use_safetensors=False,low_cpu_mem_usage=True)
@app.post('/api/v1/translate')
def translate(v:Translate,u=Depends(user)):
    deepl_key = os.getenv('DEEPL_API_KEY', '').strip()
    if deepl_key:
        try:
            import httpx
            target = {'tam_Taml':'TA','hin_Deva':'HI','deu_Latn':'DE','fra_Latn':'FR'}[v.language]
            primary_host = 'api-free.deepl.com' if deepl_key.endswith(':fx') else 'api.deepl.com'
            other_host = 'api.deepl.com' if primary_host == 'api-free.deepl.com' else 'api-free.deepl.com'
            payload = {'text':[v.text],'target_lang':target}
            headers = {'Authorization':f'DeepL-Auth-Key {deepl_key}'}
            response = httpx.post(f'https://{primary_host}/v2/translate',headers=headers,json=payload,timeout=30)
            if response.status_code == 403:
                alternate = httpx.post(f'https://{other_host}/v2/translate',headers=headers,json=payload,timeout=30)
                if alternate.status_code != 403:
                    response = alternate
            if response.is_error:
                try:
                    detail = response.json().get('message', '')
                except ValueError:
                    detail = ''
                messages = {
                    403: f'DeepL rejected the API key on both API endpoints. Recopy the active key from DeepL Account → API Keys & Limits and replace the full Render value. DeepL says: {detail or "key or permission rejected"}',
                    456: 'DeepL API character allowance has been used up. Check API Usage in your DeepL account.',
                    429: 'DeepL rate limit reached. Wait briefly and retry.',
                }
                message = messages.get(response.status_code, detail or f'DeepL returned HTTP {response.status_code}.')
                raise HTTPException(503, message)
            translated = response.json()['translations'][0]['text']
            return {'translation':translated,'model':'DeepL API','disclaimer':engine.DISCLAIMER+' Machine translation requires bilingual review.'}
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503,'Could not reach the DeepL translation service. Retry shortly and check DeepL API status.')
    if os.getenv('ENABLE_TRANSLATION')!='1': raise HTTPException(503,'Translation model not enabled. Install requirements-ai.txt and set ENABLE_TRANSLATION=1, then restart. See README.')
    try:
        import torch
        tok,model=translator(); out=[]
        for part in re.split(r'(?<=[.!?])\s+|\n+',v.text):
            if not part.strip(): continue
            inputs=tok(part,return_tensors='pt')
            if inputs['input_ids'].shape[1]>450: raise HTTPException(422,'Split long clauses into shorter segments.')
            with torch.inference_mode(): ids=model.generate(**inputs,forced_bos_token_id=tok.convert_tokens_to_ids(v.language),max_new_tokens=512)
            out.append(tok.decode(ids[0],skip_special_tokens=True))
        return {'translation':'\n'.join(out),'model':'NLLB-200 distilled 600M','disclaimer':engine.DISCLAIMER+' Machine translation requires bilingual review.'}
    except HTTPException: raise
    except Exception: raise HTTPException(503,'Model unavailable. Check installation, memory and model download.')
def pdf_bytes(title,lines):
    buf=io.BytesIO(); styles=getSampleStyleSheet(); story=[Paragraph(escape(title),styles['Title']),Spacer(1,12)]
    for line in lines: story.extend([Paragraph(escape(str(line)).replace('\n','<br/>'),styles['BodyText']),Spacer(1,8)])
    SimpleDocTemplate(buf,pagesize=A4,rightMargin=42,leftMargin=42,topMargin=42,bottomMargin=42).build(story); return buf.getvalue()
def download(data,filename,mime): return Response(data,media_type=mime,headers={'Content-Disposition':f'attachment; filename="{filename}"'})
@app.get('/api/v1/contracts/{ident}/report')
def report(ident:str,u=Depends(user)):
    d=owned(ident,u); lines=[d['filename'],f"Risk: {d['level']} | Score: {d['score']}/100",d['method'],d['disclaimer']]+[f"{f['type']} (+{f['weight']}) | clause {f['clause_id'] or 'not detected'}\n{f['evidence']}\nRecommendation: {f['recommendation']}" for f in d['findings']]+d['warnings']
    lines += ['Jurisdictions detected: '+', '.join(d.get('jurisdictions',[])),'Reference summaries (verify applicability and current law)']+[x['title']+' | '+x['section']+' | '+x['url'] for x in d.get('sources',[])]
    lines += ['Extracted entities: '+json.dumps(d['entities'],ensure_ascii=False),'Clause breakdown']+[f"Clause {c['id']} | {', '.join(c['types'])} | {c['modality']} | {c['level']}\n{c['text']}" for c in d['clauses']]
    audit(u['id'],'Report downloaded',ident)
    return download(pdf_bytes('LegalBridge AI - Contract screening report',lines),'contract-report.pdf','application/pdf')
@app.post('/api/v1/documents/generate')
def generate(v:Generate,u=Depends(user)):
    lines=[engine.DISCLAIMER,'DRAFT TEMPLATE - review before signing.',f'Parties: {v.provider} (Provider) and {v.client} (Client).',f'Purpose / scope: {v.scope}.','1. Confidentiality: Each party shall protect non-public information and use it only for the agreed purpose, subject to lawful disclosure and agreed exceptions.']
    if v.kind!='NDA': lines+= [f'2. Payment: {v.payment}. Parties should agree on invoice deadlines, currency, taxes and acceptance criteria.','3. Intellectual property: Background IP remains with its original owner. Define deliverable ownership, permitted use and transfer conditions in a signed schedule.','4. Termination: Agree on written notice, cure periods and compensation for completed work.','5. Liability: Agree on a reasonable cap, exclusions and applicable exceptions.']
    lines += [f'Governing law (proposed): {v.governing_law}. Agree on dispute resolution and obtain legal review.','Data protection: Confirm applicable obligations and agree on appropriate terms if personal data is processed.','Provider signature: __________________ Date: __________','Client signature: ____________________ Date: __________']
    if v.format=='pdf': data=pdf_bytes(v.kind,lines); mime='application/pdf'
    else:
        doc=Document(); doc.add_heading(v.kind,0)
        for line in lines: doc.add_paragraph(line)
        b=io.BytesIO(); doc.save(b); data=b.getvalue(); mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    with db() as c: c.execute('INSERT INTO generated VALUES(?,?,?)',(secrets.token_hex(12),u['id'],int(time.time())))
    audit(u['id'],'Draft generated',v.kind)
    return download(data,'draft-agreement.'+v.format,mime)
app.mount('/assets',StaticFiles(directory=ROOT/'frontend'),name='assets')
@app.get('/docs',include_in_schema=False,response_class=HTMLResponse)
def api_docs():
    return '<!doctype html><html><head><meta charset="utf-8"><title>LegalBridge AI API</title><link rel="stylesheet" href="/assets/vendor/swagger-ui.css"></head><body><div id="swagger-ui"></div><script src="/assets/vendor/swagger-ui-bundle.js"></script><script src="/assets/api-docs.js"></script></body></html>'

@app.get('/',include_in_schema=False)
def home(): return FileResponse(ROOT/'frontend'/'index.html')

