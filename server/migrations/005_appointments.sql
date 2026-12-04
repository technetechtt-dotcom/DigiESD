ALTER TABLE work_items ADD COLUMN duration_minutes integer NOT NULL DEFAULT 60 CHECK(duration_minutes BETWEEN 15 AND 240);
ALTER TABLE work_items ADD COLUMN proposed_by uuid;
ALTER TABLE work_items ADD FOREIGN KEY(tenant_id,proposed_by) REFERENCES accounts(tenant_id,id);
