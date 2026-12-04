"""Integration tests against isolated PostgreSQL; never run against a live database."""
import os
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import psycopg
from cryptography.fernet import Fernet
os.environ.update(PUBLIC_ORIGIN="https://testserver",MFA_ENCRYPTION_KEY=Fernet.generate_key().decode(),SMTP_HOST="unused",SMTP_FROM="test@example.com",SMTP_USER="unused",SMTP_PASSWORD="unused")
from fastapi.testclient import TestClient
from server import app as core
from server import operations as ops
from fastapi import HTTPException
from datetime import datetime,timezone

tenant,other=uuid4(),uuid4()
ids={name:uuid4() for name in ("org1","org2","mentor","beneficiary","outsider")}
roles={"org1":"organization","org2":"organization","mentor":"mentor","beneficiary":"beneficiary","outsider":"organization"}
secrets={name:str(uuid4()) for name in ids}
with psycopg.connect(os.environ["MIGRATION_DATABASE_URL"]) as c:
    for t in (tenant,other): c.execute("INSERT INTO tenants(id,name) VALUES(%s,'test')",(t,))
    for name,id in ids.items():
        c.execute("INSERT INTO accounts(id,tenant_id,email,name,password_hash,role,verified_at) VALUES(%s,%s,%s,%s,%s,%s,now())",(id,other if name=="outsider" else tenant,str(id)+"@example.com",name,core.ph.hash("integration-password-only"),roles[name]))
        c.execute("INSERT INTO tokens VALUES(%s,%s,'session',now()+interval '1 hour')",(core.digest(secrets[name]),id))
def headers(name): return {"origin":"https://testserver","cookie":"digiesd_session="+secrets[name]}
def req(client,name,method,path,expected,body=None):
    r=client.request(method,"/api/"+path,headers=headers(name),json=body)
    assert r.status_code==expected,(name,method,path,r.status_code,r.text)
    return r.json()
with TestClient(core.app,base_url="https://testserver") as client:
    assert client.get("/api/me").status_code==401
    assert client.post("/api/logout").status_code==403
    p=req(client,"org1","POST","operations/programmes",201,{"title":"Integration programme","description":"Test","budget":"100"})["id"]
    req(client,"beneficiary","POST","operations/programmes",403,{"title":"Unauthorized","description":"Test","budget":"100"})
    assert all(r["id"]!=p for r in req(client,"outsider","GET","operations/programmes",200))
    req(client,"outsider","PATCH","operations/programmes/"+p,404,{"status":"active"})
    req(client,"beneficiary","POST","operations/programmes/"+p+"/apply",200)
    req(client,"org1","POST","operations/programmes/"+p+"/appoint",200,{"account_id":str(ids["mentor"])})
    req(client,"org1","POST","operations/programmes/"+p+"/enrol",200,{"account_id":str(ids["beneficiary"]),"mentor_id":str(ids["mentor"])})
    req(client,"org1","PATCH","operations/programmes/"+p,200,{"status":"active"})
    task=req(client,"mentor","POST","operations/work/task",201,{"programme_id":p,"recipient_id":str(ids["beneficiary"]),"title":"Task","body":"Evidence"})["id"]
    req(client,"mentor","PATCH","operations/work/task/"+task,409,{"status":"submitted","reply":"Invalid"})
    req(client,"beneficiary","PATCH","operations/work/task/"+task,200,{"status":"submitted","reply":"Evidence"})
    req(client,"mentor","PATCH","operations/work/task/"+task,200,{"status":"completed"})
    milestones=[]
    for i in range(2):
        m=req(client,"mentor","POST","operations/work/milestone",201,{"programme_id":p,"recipient_id":str(ids["beneficiary"]),"title":"Milestone "+str(i),"body":"Evidence","amount":"75"})["id"]
        req(client,"org1","PATCH","operations/work/milestone/"+m,200,{"status":"first_approved"})
        req(client,"org1","PATCH","operations/work/milestone/"+m,409,{"status":"approved"})
        milestones.append(m)
    def approve(m):
        try: ops.transition("milestone",m,ops.Transition(status="approved"),{"id":ids["org2"],"tenant_id":tenant,"role":"organization"});return 200
        except HTTPException as e: return e.status_code
    from uuid import UUID
    with ThreadPoolExecutor(max_workers=2) as ex: results=list(ex.map(approve,map(UUID,milestones)))
    assert sorted(results)==[200,409],results
    data=req(client,"org1","GET","operations/analytics",200)
    assert sum(Decimal(str(x["approved_amount"])) for x in data["approved_commitments"])==Decimal("75")
    for fmt,magic in (("pdf",b"%PDF"),("xlsx",b"PK")):
        r=client.get("/api/operations/analytics/export/"+fmt,headers=headers("org1"))
        assert r.status_code==200 and r.content.startswith(magic)
    req(client,"outsider","GET","operations/work/task",200)
print("API authorization, tenant isolation, task lifecycle, concurrent budget approval and exports passed")
