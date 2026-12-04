from uuid import UUID,uuid4
from datetime import date
from decimal import Decimal
from fastapi import APIRouter,Depends
from pydantic import BaseModel,Field,model_validator
from psycopg.types.json import Jsonb
from . import app as core
from .operations import org,member,programme,fail,notify
router=APIRouter(prefix="/api/learning")
class Question(BaseModel):
    prompt:str=Field(min_length=1,max_length=1000)
    options:list[str]=Field(min_length=2,max_length=8)
    correct:int=Field(ge=0)
    @model_validator(mode="after")
    def check(self):
        if self.correct>=len(self.options) or any(not x.strip() or len(x)>500 for x in self.options): raise ValueError("Invalid answer options")
        return self
class Course(BaseModel):
    title:str=Field(min_length=1,max_length=200)
    description:str=Field(max_length=10000)
    modules:list[str]=Field(min_length=1,max_length=100)
    questions:list[Question]=Field(min_length=1,max_length=100)
    pass_mark:int=Field(ge=1,le=100)
class Curriculum(BaseModel):
    courses:list[UUID]=Field(max_length=100)
class Attempt(BaseModel):
    answers:list[int]=Field(max_length=100)
class Objective(BaseModel):
    programme_id:UUID
    beneficiary_id:UUID
    title:str=Field(min_length=1,max_length=200)
    kpi:str=Field(min_length=1,max_length=500)
    target:Decimal=Field(gt=0,max_digits=18,decimal_places=2)
    target_date:date
class Progress(BaseModel):
    actual:Decimal=Field(ge=0,max_digits=18,decimal_places=2)
class Return(BaseModel):
    programme_id:UUID
    month:date
    revenue:Decimal=Field(ge=0,max_digits=16,decimal_places=2)
    expenses:Decimal=Field(ge=0,max_digits=16,decimal_places=2)
    employees:int=Field(ge=0,le=10000000)
    notes:str=Field(default="",max_length=10000)
class Review(BaseModel):
    status:str
def access(c,u,p):
    programme(c,u,p)
    if u["role"]!="organization": member(c,u,p,u["id"])
def course_view(row,admin):
    row=dict(row)
    if not admin: row["questions"]=[{"prompt":q["prompt"],"options":q["options"]} for q in row["questions"]]
    return row
@router.get("/courses")
def courses(u=Depends(core.user)):
    org(u)
    with core.pool.connection() as c:
        core.scope(c,u);return c.execute("SELECT * FROM courses WHERE tenant_id=%s ORDER BY title",(u["tenant_id"],)).fetchall()
@router.post("/courses",status_code=201)
def create_course(b:Course,u=Depends(core.user)):
    org(u);id=uuid4()
    if any(not m.strip() or len(m)>10000 for m in b.modules): fail("Invalid module content",400)
    with core.pool.connection() as c:
        core.scope(c,u);c.execute("INSERT INTO courses(id,tenant_id,title,description,created_by,modules,questions,pass_mark) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",(id,u["tenant_id"],b.title,b.description,u["id"],Jsonb(b.modules),Jsonb([q.model_dump() for q in b.questions]),b.pass_mark));core.audit(c,u,"course.created",id)
    return {"id":id}
@router.get("/curriculum/{p}")
def curriculum(p:UUID,u=Depends(core.user)):
    with core.pool.connection() as c:
        core.scope(c,u);access(c,u,p)
        rows=c.execute("SELECT co.*,cu.position FROM curricula cu JOIN courses co ON co.id=cu.course_id WHERE cu.programme_id=%s ORDER BY cu.position",(p,)).fetchall()
        return [course_view(r,u["role"]=="organization") for r in rows]
@router.put("/curriculum/{p}")
def save_curriculum(p:UUID,b:Curriculum,u=Depends(core.user)):
    org(u)
    if len(set(b.courses))!=len(b.courses): fail("Duplicate courses",400)
    with core.pool.connection() as c:
        core.scope(c,u);programme(c,u,p,True)
        for id in b.courses:
            if not c.execute("SELECT 1 FROM courses WHERE id=%s AND tenant_id=%s",(id,u["tenant_id"])).fetchone(): fail("Course not found",404)
        c.execute("DELETE FROM curricula WHERE programme_id=%s",(p,))
        for i,id in enumerate(b.courses):
            c.execute("INSERT INTO curricula VALUES(%s,%s,%s,%s,%s)",(uuid4(),u["tenant_id"],p,id,i))
        core.audit(c,u,"curriculum.updated",p)
    return {"message":"Curriculum saved"}
@router.post("/curriculum/{p}/courses/{id}/attempt")
def attempt(p:UUID,id:UUID,b:Attempt,u=Depends(core.user)):
    core.require(u,"beneficiary")
    with core.pool.connection() as c:
        core.scope(c,u);access(c,u,p)
        row=c.execute("SELECT co.* FROM courses co JOIN curricula cu ON co.id=cu.course_id WHERE cu.programme_id=%s AND co.id=%s",(p,id)).fetchone()
        if not row: fail("Course not found",404)
        qs=row["questions"]
        if len(b.answers)!=len(qs) or any(a<0 or a>=len(q["options"]) for a,q in zip(b.answers,qs)): fail("Answer every question",400)
        correct=sum(a==q["correct"] for a,q in zip(b.answers,qs))
        score=100*correct//len(qs);passed=score>=row["pass_mark"]
        c.execute("INSERT INTO assessment_attempts(id,tenant_id,programme_id,course_id,account_id,score,passed) VALUES(%s,%s,%s,%s,%s,%s,%s)",(uuid4(),u["tenant_id"],p,id,u["id"],score,passed))
        core.audit(c,u,"assessment.completed",id)
    return {"score":score,"passed":passed}
@router.get("/objectives")
def objectives(u=Depends(core.user)):
    with core.pool.connection() as c:
        core.scope(c,u);return c.execute("SELECT * FROM development_objectives WHERE tenant_id=%s AND (%s='organization' OR mentor_id=%s OR beneficiary_id=%s) ORDER BY target_date",(u["tenant_id"],u["role"],u["id"],u["id"])).fetchall()
@router.post("/objectives",status_code=201)
def objective(b:Objective,u=Depends(core.user)):
    core.require(u,"mentor");id=uuid4()
    with core.pool.connection() as c:
        core.scope(c,u);access(c,u,b.programme_id)
        m=member(c,u,b.programme_id,b.beneficiary_id,"beneficiary")
        if m["mentor_id"]!=u["id"]: fail()
        c.execute("INSERT INTO development_objectives(id,tenant_id,programme_id,beneficiary_id,mentor_id,title,kpi,target,target_date) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",(id,u["tenant_id"],b.programme_id,b.beneficiary_id,u["id"],b.title,b.kpi,b.target,b.target_date));notify(c,u,b.beneficiary_id,"New development objective: "+b.title);core.audit(c,u,"objective.created",id)
    return {"id":id}
@router.patch("/objectives/{id}")
def update_objective(id:UUID,b:Progress,u=Depends(core.user)):
    core.require(u,"mentor")
    with core.pool.connection() as c:
        core.scope(c,u)
        r=c.execute("SELECT * FROM development_objectives WHERE id=%s AND mentor_id=%s FOR UPDATE",(id,u["id"])).fetchone()
        if not r: fail("Objective not found",404)
        m=member(c,u,r["programme_id"],r["beneficiary_id"],"beneficiary")
        if m["mentor_id"]!=u["id"]: fail()
        c.execute("UPDATE development_objectives SET actual=%s WHERE id=%s",(b.actual,id));core.audit(c,u,"objective.updated",id)
    return {"message":"Progress saved"}
@router.get("/returns")
def returns(u=Depends(core.user)):
    with core.pool.connection() as c:
        core.scope(c,u);return c.execute("SELECT r.* FROM business_returns r WHERE tenant_id=%s AND (%s='organization' OR beneficiary_id=%s OR EXISTS(SELECT 1 FROM programme_members m WHERE m.programme_id=r.programme_id AND m.account_id=r.beneficiary_id AND m.mentor_id=%s AND m.status='active')) ORDER BY month DESC",(u["tenant_id"],u["role"],u["id"],u["id"])).fetchall()
@router.post("/returns",status_code=201)
def submit_return(b:Return,u=Depends(core.user)):
    core.require(u,"beneficiary")
    if b.month.day!=1 or b.month>date.today(): fail("Choose a valid reporting month",400)
    with core.pool.connection() as c:
        core.scope(c,u);access(c,u,b.programme_id)
        r=c.execute("INSERT INTO business_returns(id,tenant_id,programme_id,beneficiary_id,month,revenue,expenses,employees,notes) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(programme_id,beneficiary_id,month) DO UPDATE SET revenue=excluded.revenue,expenses=excluded.expenses,employees=excluded.employees,notes=excluded.notes,status='submitted' WHERE business_returns.status='returned' RETURNING id",(uuid4(),u["tenant_id"],b.programme_id,u["id"],b.month,b.revenue,b.expenses,b.employees,b.notes)).fetchone()
        if not r: fail("Return already submitted",409)
        core.audit(c,u,"return.submitted",r["id"])
    return {"id":r["id"]}
@router.patch("/returns/{id}")
def review(id:UUID,b:Review,u=Depends(core.user)):
    org(u)
    if b.status not in ("approved","returned"): fail("Invalid decision",400)
    with core.pool.connection() as c:
        core.scope(c,u);r=c.execute("UPDATE business_returns SET status=%s WHERE id=%s AND tenant_id=%s AND status='submitted' RETURNING beneficiary_id",(b.status,id,u["tenant_id"])).fetchone()
        if not r: fail("Return not found or already reviewed",404)
        notify(c,u,r["beneficiary_id"],"Monthly return "+b.status);core.audit(c,u,"return."+b.status,id)
    return {"status":b.status}
