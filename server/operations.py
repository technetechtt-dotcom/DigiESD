from uuid import UUID, uuid4
from decimal import Decimal
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from . import app as core

router=APIRouter(prefix="/api/operations")
def conn(u):
    return core.pool.connection()
def fail(message="Access denied",code=403): raise HTTPException(code,message)
def org(u): core.require(u,"organization")
def account(c,u,id,role=None):
    row=c.execute("SELECT id,name,role FROM accounts WHERE tenant_id=%s AND id=%s AND suspended_at IS NULL AND verified_at IS NOT NULL",(u["tenant_id"],id)).fetchone()
    if not row or (role and row["role"]!=role): fail("Member not found",404)
    return row
def programme(c,u,id,lock=False):
    row=c.execute("SELECT * FROM programmes WHERE tenant_id=%s AND id=%s"+(" FOR UPDATE" if lock else ""),(u["tenant_id"],id)).fetchone()
    if not row: fail("Programme not found",404)
    return row
def member(c,u,p,id,kind=None):
    r=c.execute("SELECT * FROM programme_members WHERE tenant_id=%s AND programme_id=%s AND account_id=%s AND status='active'",(u["tenant_id"],p,id)).fetchone()
    if not r or (kind and r["kind"]!=kind): fail()
    return r
def notify(c,u,id,body):
    if id and id!=u["id"]:
        c.execute("INSERT INTO notifications(id,tenant_id,account_id,body) VALUES(%s,%s,%s,%s)",(uuid4(),u["tenant_id"],id,body))
class Programme(BaseModel):
    title:str=Field(min_length=1,max_length=200)
    description:str=Field(min_length=1,max_length=10000)
    budget:Decimal=Field(ge=0,max_digits=15,decimal_places=2)
class Status(BaseModel):
    status:str
class Member(BaseModel):
    account_id:UUID
    mentor_id:UUID|None=None
class Work(BaseModel):
    programme_id:UUID|None=None
    recipient_id:UUID|None=None
    title:str=Field(min_length=1,max_length=200)
    body:str=Field(min_length=1,max_length=10000)
    due_at:datetime|None=None
    duration_minutes:int=Field(default=60,ge=15,le=240)
    amount:Decimal|None=Field(default=None,ge=0,max_digits=15,decimal_places=2)
class Transition(Status):
    reply:str=Field(default="",max_length=10000)

@router.get("/accounts")
def accounts(u=Depends(core.user)):
    org(u)
    with conn(u) as c:
        return c.execute("SELECT id,name,email,role,suspended_at,verified_at FROM accounts WHERE tenant_id=%s ORDER BY name",(u["tenant_id"],)).fetchall()
@router.patch("/accounts/{id}")
def suspend(id:UUID,b:Status,u=Depends(core.user)):
    org(u)
    if id==u["id"] or b.status not in ("suspended","active"): fail()
    with conn(u) as c:
        row=c.execute("UPDATE accounts SET suspended_at=CASE WHEN %s='suspended' THEN now() ELSE NULL END WHERE id=%s AND tenant_id=%s AND role<>'organization' RETURNING id",(b.status,id,u["tenant_id"])).fetchone()
        if not row: fail("Member not found",404)
        c.execute("DELETE FROM tokens WHERE account_id=%s AND purpose='session'",(id,));core.audit(c,u,"account."+b.status,id)
    return {"status":b.status}
@router.get("/programmes")
def programmes(u=Depends(core.user)):
    with conn(u) as c:
        core.scope(c,u)
        return c.execute("SELECT p.* FROM programmes p WHERE p.tenant_id=%s AND (%s='organization' OR (%s='beneficiary' AND p.status='open') OR EXISTS(SELECT 1 FROM programme_members m WHERE m.programme_id=p.id AND m.account_id=%s AND m.status IN ('pending','active'))) ORDER BY p.created_at DESC",(u["tenant_id"],u["role"],u["role"],u["id"])).fetchall()
@router.post("/programmes",status_code=201)
def create(b:Programme,u=Depends(core.user)):
    org(u);id=uuid4()
    with conn(u) as c:
        core.scope(c,u);c.execute("INSERT INTO programmes(id,tenant_id,title,description,budget) VALUES(%s,%s,%s,%s,%s)",(id,u["tenant_id"],b.title,b.description,b.budget));core.audit(c,u,"programme.created",id)
    return {"id":id}
@router.patch("/programmes/{id}")
def change_programme(id:UUID,b:Status,u=Depends(core.user)):
    org(u)
    with conn(u) as c:
        core.scope(c,u);p=programme(c,u,id,True)
        if (p["status"],b.status) not in (("open","active"),("active","closed")): fail("Invalid transition",409)
        c.execute("UPDATE programmes SET status=%s WHERE id=%s",(b.status,id));core.audit(c,u,"programme."+b.status,id)
    return {"status":b.status}
@router.get("/programmes/{id}/members")
def members(id:UUID,u=Depends(core.user)):
    with conn(u) as c:
        core.scope(c,u);programme(c,u,id)
        if u["role"]!="organization": member(c,u,id,u["id"])
        return c.execute("""SELECT m.*,a.name FROM programme_members m JOIN accounts a ON a.id=m.account_id AND a.tenant_id=m.tenant_id WHERE m.programme_id=%s AND (%s='organization' OR m.account_id=%s OR m.mentor_id=%s)""",(id,u["role"],u["id"],u["id"])).fetchall()
@router.post("/programmes/{id}/apply")
def apply(id:UUID,u=Depends(core.user)):
    core.require(u,"beneficiary")
    with conn(u) as c:
        core.scope(c,u);p=programme(c,u,id,True)
        if p["status"]!="open": fail("Applications closed",409)
        r=c.execute("INSERT INTO programme_members(id,tenant_id,programme_id,account_id,kind,status) VALUES(%s,%s,%s,%s,'beneficiary','pending') ON CONFLICT DO NOTHING RETURNING id",(uuid4(),u["tenant_id"],id,u["id"])).fetchone()
        if not r: fail("Already applied",409)
        core.audit(c,u,"programme.applied",id)
    return {"status":"pending"}
@router.post("/programmes/{id}/appoint")
def appoint(id:UUID,b:Member,u=Depends(core.user)):
    org(u)
    with conn(u) as c:
        core.scope(c,u);p=programme(c,u,id,True);account(c,u,b.account_id,"mentor")
        if p["status"]=="closed": fail("Programme closed",409)
        c.execute("INSERT INTO programme_members(id,tenant_id,programme_id,account_id,kind,status) VALUES(%s,%s,%s,%s,'mentor','active') ON CONFLICT(programme_id,account_id) DO NOTHING",(uuid4(),u["tenant_id"],id,b.account_id));notify(c,u,b.account_id,"Programme appointment");core.audit(c,u,"mentor.appointed",id)
    return {"status":"active"}
@router.post("/programmes/{id}/enrol")
def enrol(id:UUID,b:Member,u=Depends(core.user)):
    org(u)
    with conn(u) as c:
        core.scope(c,u);p=programme(c,u,id,True);account(c,u,b.account_id,"beneficiary")
        if p["status"]=="closed": fail("Programme closed",409)
        if b.mentor_id: account(c,u,b.mentor_id,"mentor");member(c,u,id,b.mentor_id,"mentor")
        r=c.execute("UPDATE programme_members SET status='active',mentor_id=%s WHERE programme_id=%s AND account_id=%s AND kind='beneficiary' AND status IN ('pending','active') RETURNING id",(b.mentor_id,id,b.account_id)).fetchone()
        if not r: fail("Application not found",404)
        notify(c,u,b.account_id,"Programme enrolment updated");core.audit(c,u,"beneficiary.enrolled",id)
    return {"status":"active"}
@router.post("/programmes/{id}/decline")
def decline(id:UUID,b:Member,u=Depends(core.user)):
    org(u)
    with conn(u) as c:
        core.scope(c,u);programme(c,u,id,True)
        r=c.execute("UPDATE programme_members SET status='declined' WHERE programme_id=%s AND account_id=%s AND status='pending' RETURNING id",(id,b.account_id)).fetchone()
        if not r: fail("Pending application not found",404)
        notify(c,u,b.account_id,"Programme application declined");core.audit(c,u,"programme.declined",id)
    return {"status":"declined"}

# Explicit creation permissions and state transitions, no arbitrary record patching.
CREATORS={"development":("mentor",),"task":("mentor",),"session":("mentor",),"report":("mentor",),"milestone":("mentor",),"course":("mentor","organization"),"assessment":("mentor",),"return":("beneficiary",),"message":("mentor","beneficiary","organization"),"support":("mentor","beneficiary"),"appointment":("beneficiary",)}
@router.get("/work/{kind}")
def list_work(kind:str,u=Depends(core.user)):
    if kind not in CREATORS: fail("Unknown module",404)
    with conn(u) as c:
        core.scope(c,u)
        rows=c.execute("SELECT * FROM work_items WHERE tenant_id=%s AND kind=%s AND (%s='organization' OR author_id=%s OR recipient_id=%s) AND (kind<>'message' OR author_id=%s OR recipient_id=%s) ORDER BY created_at DESC",(u["tenant_id"],kind,u["role"],u["id"],u["id"],u["id"],u["id"])).fetchall()
        return [dict(r,allowed_actions=allowed_actions(r,u)) for r in rows]
@router.post("/work/{kind}",status_code=201)
def create_work(kind:str,b:Work,u=Depends(core.user)):
    if u["role"] not in CREATORS.get(kind,()): fail()
    id=uuid4()
    with conn(u) as c:
        core.scope(c,u)
        if kind not in ("support","message"):
            if not b.programme_id: fail("Programme required",400)
            p=programme(c,u,b.programme_id)
            if p["status"]!="active": fail("Active programme required",409)
            if u["role"]!="organization": member(c,u,b.programme_id,u["id"])
        if b.recipient_id: account(c,u,b.recipient_id)
        if kind in ("development","task","session","milestone","assessment","course") and u["role"]=="mentor":
            if not b.recipient_id: fail("Beneficiary required",400)
            m=member(c,u,b.programme_id,b.recipient_id,"beneficiary")
            if m["mentor_id"]!=u["id"]: fail()
        if kind=="course" and u["role"]=="organization":
            if not b.recipient_id: fail("Beneficiary required",400)
            member(c,u,b.programme_id,b.recipient_id,"beneficiary")
        if kind=="appointment":
            m=member(c,u,b.programme_id,u["id"],"beneficiary")
            if not b.recipient_id or m["mentor_id"]!=b.recipient_id: fail()
            if not b.due_at or b.due_at.tzinfo is None or b.due_at<=datetime.now(timezone.utc): fail("Future appointment required",400)
        if kind=="message":
            if not b.recipient_id: fail("Recipient required",400)
            if u["role"]!="organization":
                target=account(c,u,b.recipient_id)
                if target["role"]!="organization":
                    if not b.programme_id: fail("Programme required",400)
                    member(c,u,b.programme_id,u["id"]);other=member(c,u,b.programme_id,b.recipient_id)
                    if not ((other["kind"]=="beneficiary" and other["mentor_id"]==u["id"]) or (other["kind"]=="mentor" and member(c,u,b.programme_id,u["id"])["mentor_id"]==other["account_id"])): fail()
        if kind=="milestone" and (b.amount is None or b.amount<=0): fail("Positive amount required",400)
        if kind in ("support","report","return") and b.recipient_id: fail("This module is submitted to the organisation",400)
        status="assigned" if kind in ("task","course","assessment","development") else "submitted" if kind in ("report","milestone","return") else "requested" if kind in ("appointment","support") else "recorded"
        c.execute("INSERT INTO work_items(id,tenant_id,programme_id,author_id,recipient_id,kind,title,body,status,due_at,amount,duration_minutes,proposed_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",(id,u["tenant_id"],b.programme_id,u["id"],b.recipient_id,kind,b.title,b.body,status,b.due_at,b.amount,b.duration_minutes,u["id"] if kind=="appointment" else None))
        notify(c,u,b.recipient_id,kind+" added: "+b.title);core.audit(c,u,kind+".created",id)
    return {"id":id,"status":status}
@router.patch("/work/{kind}/{id}")
def transition(kind:str,id:UUID,b:Transition,u=Depends(core.user)):
    with conn(u) as c:
        core.scope(c,u)
        r=c.execute("SELECT * FROM work_items WHERE tenant_id=%s AND kind=%s AND id=%s FOR UPDATE",(u["tenant_id"],kind,id)).fetchone()
        if not r: fail("Record not found",404)
        author=r["author_id"]==u["id"];recipient=r["recipient_id"]==u["id"];admin=u["role"]=="organization"
        if not(author or recipient or admin): fail("Record not found",404)
        old,new=r["status"],b.status
        valid=False
        if kind in ("task","development","course","assessment"):
            valid=(recipient and old in ("assigned","returned") and new=="submitted" and bool(b.reply.strip())) or (author and old=="submitted" and new in ("completed","returned"))
        elif kind in ("report","milestone","return"):
            valid=admin and old=="submitted" and new in ("approved","declined")
            if kind=="milestone":
                valid=admin and ((old=="submitted" and new in ("first_approved","declined")) or (old=="first_approved" and new in ("approved","declined") and r["first_approved_by"]!=u["id"]))
        elif kind=="appointment":
            valid=new!="reschedule" and new in allowed_actions(r,u)
        elif kind=="support":
            valid=admin and old in ("requested","in_progress") and new in ("in_progress","resolved") and old!=new
        if not valid: fail("Invalid transition or permission",409)
        if kind=="appointment" and new=="accepted":
            c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(str(u["tenant_id"]),))
            if not r["due_at"] or r["due_at"]<=datetime.now(timezone.utc): fail("Appointment time has passed",409)
            conflict=c.execute("SELECT 1 FROM appointment_slots WHERE tenant_id=%s AND (mentor_id=%s OR beneficiary_id=%s) AND starts_at<%s AND ends_at>%s",(u["tenant_id"],r["recipient_id"],r["author_id"],r["due_at"]+timedelta(minutes=r["duration_minutes"]),r["due_at"])).fetchone()
            if conflict: fail("Appointment conflicts with an existing booking",409)
            c.execute("INSERT INTO appointment_slots VALUES(%s,%s,%s,%s,%s,%s)",(id,u["tenant_id"],r["recipient_id"],r["author_id"],r["due_at"],r["due_at"]+timedelta(minutes=r["duration_minutes"])))
        if kind=="appointment" and new in ("cancelled","completed"):
            c.execute("DELETE FROM appointment_slots WHERE id=%s",(id,))
        if kind=="milestone" and new=="first_approved":
            c.execute("UPDATE work_items SET first_approved_by=%s WHERE id=%s",(u["id"],id))
        if kind=="milestone" and new=="approved":
            p=programme(c,u,r["programme_id"],True)
            spent=c.execute("SELECT coalesce(sum(amount),0) AS total FROM disbursement_ledger WHERE programme_id=%s",(p["id"],)).fetchone()["total"]
            if spent+r["amount"]>p["budget"]: fail("Programme budget exceeded",409)
            c.execute("INSERT INTO disbursement_ledger(id,tenant_id,programme_id,milestone_id,amount,approved_by) VALUES(%s,%s,%s,%s,%s,%s)",(uuid4(),u["tenant_id"],p["id"],id,r["amount"],u["id"]))
        c.execute("UPDATE work_items SET status=%s,reply=%s,updated_at=now() WHERE id=%s",(new,b.reply,id));notify(c,u,r["author_id"],kind+" status: "+new);notify(c,u,r["recipient_id"],kind+" status: "+new);core.audit(c,u,kind+"."+new,id)
    return {"status":new}
@router.get("/notifications")
def notifications(u=Depends(core.user)):
    with conn(u) as c:
        core.scope(c,u);return c.execute("SELECT * FROM notifications WHERE tenant_id=%s AND account_id=%s ORDER BY created_at DESC LIMIT 200",(u["tenant_id"],u["id"])).fetchall()
@router.post("/notifications/{id}/read")
def read(id:UUID,u=Depends(core.user)):
    with conn(u) as c:
        core.scope(c,u);r=c.execute("UPDATE notifications SET read_at=coalesce(read_at,now()) WHERE id=%s AND tenant_id=%s AND account_id=%s RETURNING id",(id,u["tenant_id"],u["id"])).fetchone()
        if not r: fail("Notification not found",404)
    return {"status":"read"}
@router.get("/analytics")
def analytics(u=Depends(core.user)):
    with conn(u) as c:
        core.scope(c,u)
        rows=c.execute("SELECT kind,status,count(*) AS total FROM work_items WHERE tenant_id=%s AND (%s='organization' OR author_id=%s OR recipient_id=%s) GROUP BY kind,status",(u["tenant_id"],u["role"],u["id"],u["id"])).fetchall()
        ledger=c.execute("SELECT programme_id,sum(amount) AS approved_amount FROM disbursement_ledger WHERE tenant_id=%s GROUP BY programme_id",(u["tenant_id"],)).fetchall() if u["role"]=="organization" else []
        performance=c.execute("""SELECT month,sum(revenue) AS revenue,sum(expenses) AS expenses,sum(employees) AS employees,count(*) AS returns FROM business_returns r WHERE tenant_id=%s AND status='approved' AND (%s='organization' OR beneficiary_id=%s OR EXISTS(SELECT 1 FROM programme_members m WHERE m.programme_id=r.programme_id AND m.account_id=r.beneficiary_id AND m.mentor_id=%s AND m.status='active')) GROUP BY month ORDER BY month""",(u["tenant_id"],u["role"],u["id"],u["id"])).fetchall()
        learning=c.execute("""SELECT count(*) AS attempts,count(*) FILTER(WHERE passed) AS passed FROM assessment_attempts a WHERE tenant_id=%s AND (%s='organization' OR account_id=%s OR EXISTS(SELECT 1 FROM programme_members m WHERE m.programme_id=a.programme_id AND m.account_id=a.account_id AND m.mentor_id=%s AND m.status='active'))""",(u["tenant_id"],u["role"],u["id"],u["id"])).fetchone()
        membership=c.execute("SELECT kind,status,count(*) AS total FROM programme_members WHERE tenant_id=%s AND (%s='organization' OR account_id=%s OR mentor_id=%s) GROUP BY kind,status",(u["tenant_id"],u["role"],u["id"],u["id"])).fetchall()
    return {"work":rows,"approved_commitments":ledger,"performance":performance,"learning":learning,"membership":membership}

@router.get("/recipients")
def recipients(programme_id:UUID|None=None,u=Depends(core.user)):
    with conn(u) as c:
        core.scope(c,u)
        if u["role"]=="organization":
            return c.execute("SELECT id,name,role FROM accounts WHERE tenant_id=%s AND id<>%s AND suspended_at IS NULL AND verified_at IS NOT NULL ORDER BY name",(u["tenant_id"],u["id"])).fetchall()
        if not programme_id:
            return c.execute("SELECT id,name,role FROM accounts WHERE tenant_id=%s AND role='organization' AND suspended_at IS NULL AND verified_at IS NOT NULL ORDER BY name",(u["tenant_id"],)).fetchall()
        me=member(c,u,programme_id,u["id"])
        return c.execute("""SELECT a.id,a.name,a.role FROM accounts a LEFT JOIN programme_members m ON m.account_id=a.id AND m.programme_id=%s AND m.status='active' WHERE a.tenant_id=%s AND a.id<>%s AND a.suspended_at IS NULL AND a.verified_at IS NOT NULL AND (a.role='organization' OR m.mentor_id=%s OR a.id=%s) ORDER BY a.name""",(programme_id,u["tenant_id"],u["id"],u["id"],me["mentor_id"])).fetchall()

def allowed_actions(r,u):
    author=r["author_id"]==u["id"]; recipient=r["recipient_id"]==u["id"]; admin=u["role"]=="organization"
    old=r["status"];kind=r["kind"]
    if kind in ("task","development","course","assessment"):
        if recipient and old in ("assigned","returned"): return ["submitted"]
        if author and old=="submitted": return ["completed","returned"]
    if kind in ("report","return") and admin and old=="submitted": return ["approved","declined"]
    if kind=="milestone" and admin:
        if old=="submitted": return ["first_approved","declined"]
        if old=="first_approved" and r["first_approved_by"]!=u["id"]: return ["approved","declined"]
    if kind=="appointment" and (author or recipient):
        actions=[]
        if old=="requested" and (r["proposed_by"] or r["author_id"])!=u["id"]: actions+=["accepted","declined"]
        if old in ("requested","accepted"): actions+=["cancelled","reschedule"]
        if recipient and old=="accepted" and r["due_at"] and r["due_at"]+timedelta(minutes=r["duration_minutes"])<=datetime.now(timezone.utc): actions+=["completed"]
        return actions
    if kind=="support" and admin:
        if old=="requested": return ["in_progress","resolved"]
        if old=="in_progress": return ["resolved"]
    return []
class Reschedule(BaseModel):
    due_at:datetime
    duration_minutes:int=Field(ge=15,le=240)
@router.post("/appointments/{id}/reschedule")
def reschedule(id:UUID,b:Reschedule,u=Depends(core.user)):
    if b.due_at.tzinfo is None or b.due_at<=datetime.now(timezone.utc): fail("Future appointment required",400)
    with conn(u) as c:
        core.scope(c,u)
        r=c.execute("SELECT * FROM work_items WHERE id=%s AND tenant_id=%s AND kind='appointment' FOR UPDATE",(id,u["tenant_id"])).fetchone()
        if not r or "reschedule" not in allowed_actions(r,u): fail("Appointment unavailable",404)
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(str(u["tenant_id"]),))
        c.execute("DELETE FROM appointment_slots WHERE id=%s",(id,))
        c.execute("UPDATE work_items SET due_at=%s,duration_minutes=%s,proposed_by=%s,status='requested',updated_at=now() WHERE id=%s",(b.due_at,b.duration_minutes,u["id"],id))
        notify(c,u,r["author_id"],"Appointment rescheduling requested");notify(c,u,r["recipient_id"],"Appointment rescheduling requested");core.audit(c,u,"appointment.rescheduled",id)
    return {"status":"requested"}

@router.get("/analytics/export/{format}")
def export_analytics(format:str,u=Depends(core.user)):
    from io import BytesIO
    from fastapi import Response
    from reportlab.pdfgen import canvas
    from openpyxl import Workbook
    data=analytics(u)
    sections=[("Workflow activity",data["work"]),("Membership",data["membership"]),("Approved commitments",data["approved_commitments"]),("Monthly performance",data["performance"]),("Learning",[data["learning"]])]
    output=BytesIO()
    if format=="xlsx":
        wb=Workbook();wb.remove(wb.active)
        for name,rows in sections:
            ws=wb.create_sheet(name)
            if rows:
                keys=list(rows[0]);ws.append(keys)
                for row in rows: ws.append([float(row[k]) if isinstance(row[k],Decimal) else str(row[k]) if row[k] is not None else None for k in keys])
                ws.freeze_panes="A2"
        wb.save(output);mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif format=="pdf":
        pdf=canvas.Canvas(output);y=790
        def line(value):
            nonlocal y
            if y<55: pdf.showPage();y=790
            pdf.setFont("Helvetica",10);pdf.drawString(40,y,value[:105]);y-=16
        line("DigiESD | Programme analytics")
        for name,rows in sections:
            line("");line(name)
            if not rows: line("No records")
            for row in rows:
                for key,value in row.items(): line(str(key)+": "+str(value))
                line("")
        pdf.save();mime="application/pdf"
    else: fail("Unknown export format",404)
    return Response(output.getvalue(),media_type=mime,headers={"Content-Disposition":"attachment; filename=digiesd-analytics."+format})
