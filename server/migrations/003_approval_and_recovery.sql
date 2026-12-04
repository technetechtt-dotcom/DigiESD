ALTER TABLE work_items ADD COLUMN first_approved_by uuid;
ALTER TABLE work_items ADD FOREIGN KEY(tenant_id,first_approved_by) REFERENCES accounts(tenant_id,id);
CREATE TABLE mfa_recovery_codes(account_id uuid NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,digest text NOT NULL,PRIMARY KEY(account_id,digest));
CREATE TABLE appointment_slots(id uuid PRIMARY KEY REFERENCES work_items(id) ON DELETE CASCADE,tenant_id uuid NOT NULL REFERENCES tenants(id),mentor_id uuid NOT NULL,beneficiary_id uuid NOT NULL,starts_at timestamptz NOT NULL,ends_at timestamptz NOT NULL CHECK(ends_at>starts_at),FOREIGN KEY(tenant_id,mentor_id) REFERENCES accounts(tenant_id,id),FOREIGN KEY(tenant_id,beneficiary_id) REFERENCES accounts(tenant_id,id));
ALTER TABLE appointment_slots ENABLE ROW LEVEL SECURITY;
ALTER TABLE appointment_slots FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_scope ON appointment_slots USING(tenant_id::text=current_setting('app.tenant',true)) WITH CHECK(tenant_id::text=current_setting('app.tenant',true));
CREATE INDEX appointment_slot_lookup ON appointment_slots(tenant_id,mentor_id,starts_at,ends_at);
