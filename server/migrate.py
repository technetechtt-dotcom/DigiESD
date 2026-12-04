import os
from pathlib import Path
import hashlib
import psycopg
with psycopg.connect(os.environ.get("MIGRATION_DATABASE_URL") or os.environ["DATABASE_URL"]) as conn:
    conn.execute("SELECT pg_advisory_xact_lock(734621)")
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version text PRIMARY KEY, checksum text NOT NULL)")
    for path in sorted((Path(__file__).parent / "migrations").glob("*.sql")):
        data = path.read_bytes()
        checksum = hashlib.sha256(data).hexdigest()
        row = conn.execute("SELECT checksum FROM schema_migrations WHERE version=%s",(path.name,)).fetchone()
        if row:
            if row[0] != checksum: raise RuntimeError("Migration checksum mismatch: "+path.name)
            continue
        conn.execute(data.decode(), prepare=False)
        conn.execute("INSERT INTO schema_migrations VALUES(%s,%s)",(path.name,checksum))
