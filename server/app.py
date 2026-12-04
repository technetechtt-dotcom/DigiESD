import os, hashlib, secrets, smtplib, ssl, time, re, socket, struct, asyncio
from email.message import EmailMessage
from pathlib import Path
from uuid import uuid4, UUID
from decimal import Decimal
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request, Response, Depends, UploadFile, File, Form, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, EmailStr, Field
from psycopg_pool import ConnectionPool
from psycopg.rows import dict_row
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet
import pyotp

ph=PasswordHasher()
dummy=ph.hash(secrets.token_urlsafe(32))
pool=None
origin=os.environ.get("PUBLIC_ORIGIN","").rstrip("/")
cookie="digiesd_session"
@asynccontextmanager
async def lifespan(app):
    global pool
    if not origin.startswith("https://"): raise RuntimeError("HTTPS PUBLIC_ORIGIN required")
    Fernet(os.environ["MFA_ENCRYPTION_KEY"].encode())
    for k in ("SMTP_HOST","SMTP_FROM","SMTP_USER","SMTP_PASSWORD"): os.environ[k]
    pool=ConnectionPool(os.environ["DATABASE_URL"],kwargs={"row_factory":dict_row},open=False)
    pool.open(wait=True)
    try:
        with pool.connection() as c:
            unsafe=c.execute("SELECT rolsuper OR rolbypassrls AS unsafe FROM pg_roles WHERE rolname=current_user").fetchone()
            if unsafe["unsafe"]: raise RuntimeError("Runtime database role must not bypass RLS")
        yield
    finally: pool.close()
app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None)
@app.middleware("http")
async def security(request,call_next):
    if request.method not in ("GET","HEAD","OPTIONS") and request.url.path.startswith("/api/") and request.headers.get("origin")!=origin:
        return Response(status_code=403)
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["Strict-Transport-Security"]="max-age=31536000"
    if request.url.path.startswith("/api/"): response.headers["Cache-Control"]="no-store"
    return response
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def token(c,uid,purpose,hours):
    raw=secrets.token_urlsafe(32)
    c.execute("INSERT INTO tokens VALUES(%s,%s,%s,now()+%s*interval '1 hour')",(digest(raw),uid,purpose,hours))
    return raw
def mail(email,subject,body):
    msg=EmailMessage(); msg["From"]=os.environ["SMTP_FROM"]; msg["To"]=email; msg["Subject"]=subject; msg.set_content(body)
    with smtplib.SMTP_SSL(os.environ["SMTP_HOST"],int(os.environ.get("SMTP_PORT","465")),context=ssl.create_default_context(),timeout=10) as s:
        s.login(os.environ["SMTP_USER"],os.environ["SMTP_PASSWORD"]); s.send_message(msg)
def limit(key,maxhits=10):
    with pool.connection() as c:
        row=c.execute("""INSERT INTO rate_limits VALUES(%s,1,now()+interval '15 minutes') ON CONFLICT(key) DO UPDATE SET hits=CASE WHEN rate_limits.expires_at<now() THEN 1 ELSE rate_limits.hits+1 END, expires_at=CASE WHEN rate_limits.expires_at<now() THEN now()+interval '15 minutes' ELSE rate_limits.expires_at END RETURNING hits""",(digest(key),)).fetchone()
    if row["hits"]>maxhits: raise HTTPException(429,"Too many attempts")
def scope(c,u):
    for key,val in (("tenant",u["tenant_id"]),("actor",u["id"]),("role",u["role"])):
        c.execute("SELECT set_config(%s,%s,true)",("app."+key,str(val)))
def user(request:Request):
    return session_user(request.cookies.get(cookie,""))
def session_user(raw):
    with pool.connection() as c:
        u=c.execute("""SELECT a.id,a.tenant_id,a.name,a.email,a.role,a.mfa_secret FROM accounts a JOIN tokens t ON a.id=t.account_id WHERE t.digest=%s AND t.purpose='session' AND t.expires_at>now() AND a.verified_at IS NOT NULL AND a.suspended_at IS NULL""",(digest(raw),)).fetchone()
    if not u: raise HTTPException(401,"Sign in required")
    return u
def require(u,role):
    if u["role"]!=role: raise HTTPException(403,"Access denied")
def audit(c,u,action,target=None):
    c.execute("INSERT INTO audit_events(tenant_id,actor_id,action,target_id) VALUES(%s,%s,%s,%s)",(u["tenant_id"],u["id"],action,target))
def clean(u): return {k:v for k,v in u.items() if k!="mfa_secret"}|{"mfa_enabled":bool(u["mfa_secret"])}
class Register(BaseModel):
    email:EmailStr
    name:str=Field(min_length=1,max_length=200)
    password:str=Field(min_length=12,max_length=128)
    organization:str=Field(default="",max_length=200)
    invitation:str=Field(default="",max_length=200)
class Login(BaseModel):
    email:EmailStr
    password:str=Field(max_length=128)
    otp:str=Field(default="",max_length=80)
class Email(BaseModel): email:EmailStr
class Token(BaseModel): token:str=Field(min_length=20,max_length=200)
class Reset(Token): password:str=Field(min_length=12,max_length=128)
class Invite(Email): role:str
class MFA(BaseModel): code:str=Field(min_length=6,max_length=6); secret:str=Field(min_length=32,max_length=64)
class Funding(BaseModel):
    title:str=Field(min_length=1,max_length=200)
    amount:Decimal=Field(gt=0,max_digits=15,decimal_places=2)
    motivation:str=Field(min_length=10,max_length=10000)
class Decision(BaseModel): status:str
@app.get("/api/health")
def health():
    with pool.connection() as c: c.execute("SELECT 1")
    return {"status":"ok"}
@app.post("/api/register",status_code=202)
def register(b:Register,request:Request):
    email=b.email.lower(); limit("register:"+request.client.host,15); limit("register:"+email,4)
    with pool.connection() as c:
        if c.execute("SELECT 1 FROM accounts WHERE email=%s",(email,)).fetchone(): return {"message":"If eligible, check your email."}
        uid=uuid4()
        if b.invitation:
            inv=c.execute("DELETE FROM invitations WHERE digest=%s AND email=%s AND expires_at>now() RETURNING tenant_id,role",(digest(b.invitation),email)).fetchone()
            if not inv: raise HTTPException(400,"Invalid invitation")
            tenant,role=inv["tenant_id"],inv["role"]
        else:
            if not b.organization.strip(): raise HTTPException(400,"Organisation name required")
            tenant,role=uuid4(),"organization"
            c.execute("INSERT INTO tenants(id,name) VALUES(%s,%s)",(tenant,b.organization.strip()))
        c.execute("INSERT INTO accounts(id,tenant_id,email,name,password_hash,role) VALUES(%s,%s,%s,%s,%s,%s)",(uid,tenant,email,b.name.strip(),ph.hash(b.password),role))
        raw=token(c,uid,"verify",24)
        mail(email,"Verify DigiESD account","Verification code: "+raw+"\nOpen "+origin+" and choose Verify.")
    return {"message":"If eligible, check your email."}
@app.post("/api/verify")
def verify(b:Token):
    with pool.connection() as c:
        row=c.execute("DELETE FROM tokens WHERE digest=%s AND purpose='verify' AND expires_at>now() RETURNING account_id",(digest(b.token),)).fetchone()
        if not row: raise HTTPException(400,"Invalid or expired code")
        c.execute("UPDATE accounts SET verified_at=now() WHERE id=%s",(row["account_id"],))
    return {"message":"Email verified"}
@app.post("/api/login")
def login(b:Login,request:Request,response:Response):
    email=b.email.lower();limit("login-ip:"+request.client.host,40);limit("login:"+email,8)
    with pool.connection() as c:
        u=c.execute("SELECT * FROM accounts WHERE email=%s FOR UPDATE",(email,)).fetchone()
        try: valid=ph.verify(u["password_hash"] if u else dummy,b.password)
        except VerificationError: valid=False
        if not u or not valid or not u["verified_at"] or u["suspended_at"]: raise HTTPException(401,"Invalid credentials or unverified email")
        if u["mfa_secret"]:
            secret=Fernet(os.environ["MFA_ENCRYPTION_KEY"].encode()).decrypt(bytes(u["mfa_secret"])).decode()
            step=int(time.time())//30
            if pyotp.TOTP(secret).verify(b.otp) and step>u["mfa_last_step"]:
                c.execute("UPDATE accounts SET mfa_last_step=%s WHERE id=%s",(step,u["id"]))
            else:
                recovery=c.execute("DELETE FROM mfa_recovery_codes WHERE account_id=%s AND digest=%s RETURNING account_id",(u["id"],digest(b.otp))).fetchone()
                if not recovery: raise HTTPException(401,"Invalid or reused MFA code")
                audit(c,u,"mfa.recovery_used")
        raw=token(c,u["id"],"session",12)
        audit(c,u,"login")
    response.set_cookie(cookie,raw,max_age=43200,httponly=True,secure=True,samesite="strict",path="/")
    return {"name":u["name"],"role":u["role"]}
@app.post("/api/logout")
def logout(request:Request,response:Response):
    with pool.connection() as c: c.execute("DELETE FROM tokens WHERE digest=%s AND purpose='session'",(digest(request.cookies.get(cookie,"")),))
    response.delete_cookie(cookie,path="/",secure=True,httponly=True,samesite="strict")
    return {"message":"Signed out"}
@app.get("/api/me")
def me(u=Depends(user)): return clean(u)
@app.post("/api/recovery",status_code=202)
def recovery(b:Email,request:Request):
    email=b.email.lower();limit("recovery-ip:"+request.client.host,20);limit("recovery:"+email,4)
    with pool.connection() as c:
        u=c.execute("SELECT id FROM accounts WHERE email=%s AND verified_at IS NOT NULL",(email,)).fetchone()
        if u:
            c.execute("DELETE FROM tokens WHERE account_id=%s AND purpose='reset'",(u["id"],))
            raw=token(c,u["id"],"reset",1);mail(email,"DigiESD password recovery","Reset code: "+raw+"\nOpen "+origin+" and choose Reset.")
    return {"message":"If eligible, check your email."}
@app.post("/api/reset")
def reset(b:Reset):
    with pool.connection() as c:
        row=c.execute("DELETE FROM tokens WHERE digest=%s AND purpose='reset' AND expires_at>now() RETURNING account_id",(digest(b.token),)).fetchone()
        if not row: raise HTTPException(400,"Invalid or expired code")
        c.execute("UPDATE accounts SET password_hash=%s WHERE id=%s",(ph.hash(b.password),row["account_id"]))
        c.execute("DELETE FROM tokens WHERE account_id=%s AND purpose IN ('session','reset')",(row["account_id"],))
    return {"message":"Password updated; sign in again"}
@app.post("/api/invitations")
def invite(b:Invite,u=Depends(user)):
    require(u,"organization")
    if b.role not in ("mentor","beneficiary"): raise HTTPException(400,"Invalid role")
    raw=secrets.token_urlsafe(32)
    with pool.connection() as c:
        c.execute("INSERT INTO invitations VALUES(%s,%s,%s,%s,now()+interval '48 hours')",(digest(raw),u["tenant_id"],b.email.lower(),b.role))
        mail(b.email,"DigiESD invitation","Invitation code: "+raw+"\nRegister at "+origin)
        audit(c,u,"invitation.created")
    return {"message":"Invitation sent"}
@app.post("/api/mfa/setup")
def setup(u=Depends(user)):
    if u["mfa_secret"]: raise HTTPException(409,"MFA already enabled")
    secret=pyotp.random_base32()
    return {"secret":secret,"uri":pyotp.TOTP(secret).provisioning_uri(u["email"],issuer_name="DigiESD")}
@app.post("/api/mfa/enable")
def enable(b:MFA,u=Depends(user)):
    try: valid=pyotp.TOTP(b.secret).verify(b.code)
    except Exception: valid=False
    if not valid: raise HTTPException(400,"Invalid code")
    with pool.connection() as c:
        row=c.execute("UPDATE accounts SET mfa_secret=%s,mfa_last_step=%s WHERE id=%s AND mfa_secret IS NULL RETURNING id",(Fernet(os.environ["MFA_ENCRYPTION_KEY"].encode()).encrypt(b.secret.encode()),int(time.time())//30,u["id"])).fetchone()
        if not row: raise HTTPException(409,"MFA already enabled")
        codes=[secrets.token_urlsafe(24) for _ in range(10)]
        for code in codes:
            c.execute("INSERT INTO mfa_recovery_codes VALUES(%s,%s)",(u["id"],digest(code)))
        c.execute("DELETE FROM tokens WHERE account_id=%s AND purpose='session'",(u["id"],));audit(c,u,"mfa.enabled")
    return {"message":"MFA enabled; sign in again","recovery_codes":codes}
@app.get("/api/funding")
def funding(u=Depends(user)):
    with pool.connection() as c:
        scope(c,u);return c.execute("SELECT id,title,amount,motivation,status,created_at FROM funding_applications WHERE tenant_id=%s ORDER BY created_at DESC",(u["tenant_id"],)).fetchall()
@app.post("/api/funding",status_code=201)
def apply(b:Funding,u=Depends(user)):
    require(u,"beneficiary");id=uuid4()
    with pool.connection() as c:
        scope(c,u);c.execute("INSERT INTO funding_applications(id,tenant_id,owner_id,title,amount,motivation) VALUES(%s,%s,%s,%s,%s,%s)",(id,u["tenant_id"],u["id"],b.title,b.amount,b.motivation));audit(c,u,"funding.submitted",id)
    return {"id":id}
@app.patch("/api/funding/{id}")
def review(id:UUID,b:Decision,u=Depends(user)):
    require(u,"organization")
    if b.status not in ("approved","declined"): raise HTTPException(400,"Invalid decision")
    with pool.connection() as c:
        scope(c,u);row=c.execute("UPDATE funding_applications SET status=%s WHERE id=%s AND tenant_id=%s AND status='submitted' RETURNING id",(b.status,id,u["tenant_id"])).fetchone()
        if not row: raise HTTPException(404,"Application not found or already decided")
        audit(c,u,"funding."+b.status,id)
    return {"message":"Decision recorded"}
@app.get("/api/documents")
def documents(u=Depends(user)):
    with pool.connection() as c:
        scope(c,u);return c.execute("SELECT id,filename,category,status,scan_status,created_at FROM documents WHERE tenant_id=%s ORDER BY created_at DESC",(u["tenant_id"],)).fetchall()
def scan_pdf(content):
    host=os.environ.get("CLAMAV_HOST")
    if not host: raise HTTPException(503,"Malware scanner unavailable")
    try:
        with socket.create_connection((host,int(os.environ.get("CLAMAV_PORT","3310"))),timeout=15) as s:
            s.sendall(b"zINSTREAM\x00")
            for offset in range(0,len(content),65536):
                chunk=content[offset:offset+65536];s.sendall(struct.pack("!I",len(chunk))+chunk)
            s.sendall(struct.pack("!I",0))
            result=b""
            while len(result)<4096 and b"\x00" not in result:
                data=s.recv(1024)
                if not data: break
                result+=data
            if result.rstrip(b"\x00").endswith(b": OK"): return True
            if result.rstrip(b"\x00").endswith(b" FOUND"): return False
            raise HTTPException(503,"Malware scanner returned an invalid result")
    except OSError: raise HTTPException(503,"Malware scanner unavailable")
@app.post("/api/documents",status_code=201)
def upload(file:UploadFile=File(...),category:str=Form(...),u=Depends(user)):
    require(u,"beneficiary")
    content=file.file.read(5242881)
    if not content.startswith(b"%PDF-") or len(content)>5242880: raise HTTPException(400,"PDF up to 5 MB required")
    if category not in ("CIPC","Tax","B-BBEE","UIF","Financial","Other"): raise HTTPException(400,"Invalid category")
    if not scan_pdf(content): raise HTTPException(400,"Document failed malware scan")
    name=re.sub(r"[^a-zA-Z0-9._-]","_",file.filename or "document.pdf")[:150];id=uuid4()
    with pool.connection() as c:
        scope(c,u);c.execute("INSERT INTO documents(id,tenant_id,owner_id,filename,category,mime,content,scan_status) VALUES(%s,%s,%s,%s,%s,'application/pdf',%s,'clean')",(id,u["tenant_id"],u["id"],name,category,content));audit(c,u,"document.uploaded",id)
    return {"id":id}
@app.get("/api/documents/{id}/download")
def download(id:UUID,u=Depends(user)):
    with pool.connection() as c:
        scope(c,u);row=c.execute("SELECT filename,content FROM documents WHERE id=%s AND tenant_id=%s AND scan_status='clean'",(id,u["tenant_id"])).fetchone()
        if not row: raise HTTPException(404,"Document not found")
        audit(c,u,"document.downloaded",id)
    return Response(bytes(row["content"]),media_type="application/octet-stream",headers={"Content-Disposition":'attachment; filename="'+row["filename"]+'"'})
@app.patch("/api/documents/{id}")
def review_document(id:UUID,b:Decision,u=Depends(user)):
    require(u,"organization")
    if b.status not in ("accepted","rejected"): raise HTTPException(400,"Invalid decision")
    with pool.connection() as c:
        scope(c,u);row=c.execute("UPDATE documents SET status=%s WHERE id=%s AND tenant_id=%s AND status='pending' AND scan_status='clean' RETURNING id",(b.status,id,u["tenant_id"])).fetchone()
        if not row: raise HTTPException(404,"Document not found or already reviewed")
        audit(c,u,"document."+b.status,id)
    return {"message":"Review recorded"}
@app.get("/api/documents/{id}/preview")
def preview(id:UUID,u=Depends(user)):
    import fitz
    with pool.connection() as c:
        scope(c,u);row=c.execute("SELECT content FROM documents WHERE id=%s AND tenant_id=%s AND scan_status='clean'",(id,u["tenant_id"])).fetchone()
        if not row: raise HTTPException(404,"Document not found")
        audit(c,u,"document.previewed",id)
    try:
        with fitz.open(stream=bytes(row["content"]),filetype="pdf") as doc:
            if not len(doc) or doc.is_encrypted: raise ValueError("Unsupported PDF")
            page=doc[0]; scale=min(1.5,1200/max(page.rect.width,page.rect.height,1))
            pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
            return Response(pix.tobytes("png"),media_type="image/png",headers={"Cache-Control":"no-store"})
    except Exception: raise HTTPException(422,"Preview unavailable")
@app.websocket("/api/messages/live")
async def live_messages(ws:WebSocket):
    if ws.headers.get("origin")!=origin:
        await ws.close(code=1008);return
    raw=ws.cookies.get(cookie,"")
    try: await asyncio.to_thread(session_user,raw)
    except HTTPException:
        await ws.close(code=1008);return
    await ws.accept()
    last=None
    def snapshot():
        u=session_user(raw)
        with pool.connection() as c:
            scope(c,u)
            return c.execute("SELECT id,author_id,recipient_id,title,body,status,created_at FROM work_items WHERE tenant_id=%s AND kind='message' AND (author_id=%s OR recipient_id=%s) ORDER BY created_at DESC LIMIT 200",(u["tenant_id"],u["id"],u["id"])).fetchall()
    from fastapi.encoders import jsonable_encoder
    try:
        while True:
            rows=jsonable_encoder(await asyncio.to_thread(snapshot))
            if rows!=last:
                await ws.send_json({"type":"messages","rows":rows});last=rows
            try:
                event=await asyncio.wait_for(ws.receive(),timeout=2)
                if event["type"]=="websocket.disconnect": return
            except asyncio.TimeoutError: pass
    except HTTPException:
        await ws.close(code=1008)
    except (WebSocketDisconnect,RuntimeError): return
from .operations import router as operations_router
app.include_router(operations_router)
from .learning import router as learning_router
app.include_router(learning_router)
dist=Path(__file__).resolve().parent.parent/"dist"
if dist.exists():
    app.mount("/assets",StaticFiles(directory=dist/"assets"),name="assets")
    @app.get("/")
    def index(): return FileResponse(dist/"index.html")
