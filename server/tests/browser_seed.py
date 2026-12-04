import os
from uuid import uuid4
import psycopg
from argon2 import PasswordHasher
with psycopg.connect(os.environ["MIGRATION_DATABASE_URL"]) as c:
    tenant=uuid4()
    c.execute("INSERT INTO tenants(id,name) VALUES(%s,'Browser test organisation')",(tenant,))
    for role in ("organization","mentor","beneficiary"):
        c.execute("INSERT INTO accounts(id,tenant_id,email,name,password_hash,role,verified_at) VALUES(%s,%s,%s,%s,%s,%s,now())",(uuid4(),tenant,role+"@example.com",role,PasswordHasher().hash("Browser-test-only-123"),role))
