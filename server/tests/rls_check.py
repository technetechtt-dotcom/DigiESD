import os
from uuid import uuid4
import psycopg
a,b,actor_a,actor_b,p= [uuid4() for _ in range(5)]
with psycopg.connect(os.environ["MIGRATION_DATABASE_URL"]) as c:
    for tenant,actor in ((a,actor_a),(b,actor_b)):
        c.execute("INSERT INTO tenants(id,name) VALUES(%s,'test')",(tenant,))
        c.execute("INSERT INTO accounts(id,tenant_id,email,name,password_hash,role) VALUES(%s,%s,%s,'test','unused','organization')",(actor,tenant,str(actor)+'@example.test'))
    c.execute("INSERT INTO programmes(id,tenant_id,title,description,budget) VALUES(%s,%s,'test','test',100)",(p,a))
with psycopg.connect(os.environ["DATABASE_URL"]) as c:
    for key,value in (("tenant",b),("actor",actor_b),("role","organization")):
        c.execute("SELECT set_config(%s,%s,true)",("app."+key,str(value)))
    assert c.execute("SELECT id FROM programmes WHERE id=%s",(p,)).fetchone() is None
    assert c.execute("UPDATE programmes SET title='unauthorized' WHERE id=%s RETURNING id",(p,)).fetchone() is None
    try:
        with c.transaction():
            c.execute("INSERT INTO programmes(id,tenant_id,title,description,budget) VALUES(%s,%s,'bad','bad',0)",(uuid4(),a))
        raise AssertionError("Cross-tenant insert allowed")
    except psycopg.errors.InsufficientPrivilege:
        pass
with psycopg.connect(os.environ["DATABASE_URL"]) as c:
    c.execute("SELECT set_config('app.tenant',%s,true)",(str(a),))
    assert c.execute("SELECT id FROM programmes WHERE id=%s",(p,)).fetchone() is not None
print("Programme RLS read, update and insert isolation passed")
