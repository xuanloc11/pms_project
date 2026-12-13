-- Generated from the current Alembic chain. Fresh database only.
DO $$ BEGIN
IF current_database() !~ '^pms_test_' THEN
    RAISE EXCEPTION 'This script requires a dedicated pms_test_ database';
END IF;
END $$;
BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001_backend_baseline

INSERT INTO alembic_version (version_num) VALUES ('0001_backend_baseline') RETURNING alembic_version.version_num;

-- Running upgrade 0001_backend_baseline -> 0002_identity

CREATE TABLE users (
    id VARCHAR(40) NOT NULL,
    name VARCHAR(160) NOT NULL,
    email VARCHAR(254) NOT NULL,
    password_hash TEXT NOT NULL,
    global_role VARCHAR(30) NOT NULL,
    active BOOLEAN NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_users PRIMARY KEY (id),
    CONSTRAINT ck_users_global_role CHECK (global_role IN ('USER','SUPER_ADMIN','SYSTEM_MANAGER')),
    CONSTRAINT uq_users_email UNIQUE (email)
);

CREATE TABLE tenants (
    id VARCHAR(40) NOT NULL,
    name VARCHAR(160) NOT NULL,
    status VARCHAR(20) NOT NULL,
    settings JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_tenants PRIMARY KEY (id),
    CONSTRAINT ck_tenants_status CHECK (status IN ('active','suspended'))
);

CREATE TABLE tenant_users (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    role VARCHAR(30) NOT NULL,
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_tenant_users PRIMARY KEY (id),
    CONSTRAINT uq_tenant_users_tenant_id_user_id UNIQUE (tenant_id, user_id),
    CONSTRAINT ck_tenant_users_tenant_role CHECK (role IN ('HOTEL_OWNER','FRONT_DESK','HOUSEKEEPING','ACCOUNTANT')),
    CONSTRAINT fk_tenant_users_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_tenant_users_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE auth_sessions (
    token_hash VARCHAR(64) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    csrf_token VARCHAR(64) NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_auth_sessions PRIMARY KEY (token_hash),
    CONSTRAINT fk_auth_sessions_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_auth_sessions_user_id ON auth_sessions (user_id);

CREATE TABLE login_attempts (
    key VARCHAR(64) NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL,
    attempts INTEGER NOT NULL,
    CONSTRAINT pk_login_attempts PRIMARY KEY (key)
);

CREATE TABLE audit_logs (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40),
    user_id VARCHAR(40),
    event VARCHAR(80) NOT NULL,
    entity_type VARCHAR(60) NOT NULL,
    entity_id VARCHAR(80) NOT NULL,
    details JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_audit_logs PRIMARY KEY (id),
    CONSTRAINT fk_audit_logs_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_audit_logs_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_audit_logs_tenant_id ON audit_logs (tenant_id);

ALTER TABLE "tenant_users" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "tenant_users" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "tenant_users" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE POLICY self_memberships ON tenant_users FOR SELECT
      USING (user_id = nullif(current_setting('app.user_id',true),''));

ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;

ALTER TABLE tenants FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_access ON tenants USING (
      coalesce(current_setting('app.is_system', true),'') = 'true' OR id = nullif(current_setting('app.tenant_id',true),'') OR
      EXISTS (SELECT 1 FROM tenant_users m WHERE m.tenant_id=tenants.id
        AND m.user_id=nullif(current_setting('app.user_id',true),'') AND m.active))
      WITH CHECK (coalesce(current_setting('app.is_system', true),'') = 'true' OR id = nullif(current_setting('app.tenant_id',true),''));

ALTER TABLE "audit_logs" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "audit_logs" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "audit_logs" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "audit_logs" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

UPDATE alembic_version SET version_num='0002_identity' WHERE alembic_version.version_num = '0001_backend_baseline';

-- Running upgrade 0002_identity -> 0003_catalog

CREATE TABLE room_types (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    name VARCHAR(120) NOT NULL,
    base_price NUMERIC(19, 4) NOT NULL,
    capacity INTEGER NOT NULL,
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_room_types PRIMARY KEY (id),
    CONSTRAINT uq_room_types_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT uq_room_types_tenant_name UNIQUE (tenant_id, name),
    CONSTRAINT ck_room_types_nonnegative_price CHECK (base_price >= 0),
    CONSTRAINT ck_room_types_valid_capacity CHECK (capacity BETWEEN 1 AND 50),
    CONSTRAINT fk_room_types_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE TABLE physical_rooms (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    room_type_id VARCHAR(40) NOT NULL,
    number VARCHAR(40) NOT NULL,
    condition VARCHAR(20) NOT NULL,
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_physical_rooms PRIMARY KEY (id),
    CONSTRAINT uq_physical_rooms_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_physical_rooms_tenant_id_room_type_id_room_types FOREIGN KEY(tenant_id, room_type_id) REFERENCES room_types (tenant_id, id),
    CONSTRAINT uq_physical_rooms_tenant_number UNIQUE (tenant_id, number),
    CONSTRAINT ck_physical_rooms_valid_condition CHECK (condition IN ('clean','dirty','maintenance')),
    CONSTRAINT fk_physical_rooms_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE TABLE masters (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    catalog VARCHAR(40) NOT NULL,
    name VARCHAR(160) NOT NULL,
    data JSONB NOT NULL,
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_masters PRIMARY KEY (id),
    CONSTRAINT uq_masters_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT uq_masters_tenant_catalog_name UNIQUE (tenant_id, catalog, name),
    CONSTRAINT fk_masters_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE TABLE daily_rates (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    room_type_id VARCHAR(40) NOT NULL,
    date DATE NOT NULL,
    price NUMERIC(19, 4) NOT NULL,
    stop_sell BOOLEAN NOT NULL,
    CONSTRAINT pk_daily_rates PRIMARY KEY (id),
    CONSTRAINT uq_daily_rates_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_daily_rates_tenant_id_room_type_id_room_types FOREIGN KEY(tenant_id, room_type_id) REFERENCES room_types (tenant_id, id),
    CONSTRAINT uq_daily_rates_tenant_type_date UNIQUE (tenant_id, room_type_id, date),
    CONSTRAINT ck_daily_rates_nonnegative_price CHECK (price >= 0),
    CONSTRAINT fk_daily_rates_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE TABLE room_blocks (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    room_id VARCHAR(40) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    reason VARCHAR(500) NOT NULL,
    CONSTRAINT pk_room_blocks PRIMARY KEY (id),
    CONSTRAINT uq_room_blocks_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_room_blocks_tenant_id_room_id_physical_rooms FOREIGN KEY(tenant_id, room_id) REFERENCES physical_rooms (tenant_id, id),
    CONSTRAINT ck_room_blocks_valid_dates CHECK (end_date > start_date),
    CONSTRAINT fk_room_blocks_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE TABLE room_type_availability (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    room_type_id VARCHAR(40) NOT NULL,
    date DATE NOT NULL,
    total_rooms INTEGER NOT NULL,
    booked_rooms INTEGER NOT NULL,
    CONSTRAINT pk_room_type_availability PRIMARY KEY (id),
    CONSTRAINT uq_room_type_availability_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_room_type_availability_tenant_id_room_type_id_room_types FOREIGN KEY(tenant_id, room_type_id) REFERENCES room_types (tenant_id, id),
    CONSTRAINT uq_room_type_availability_tenant_type_date UNIQUE (tenant_id, room_type_id, date),
    CONSTRAINT ck_room_type_availability_valid_inventory CHECK (total_rooms >= 0 AND booked_rooms >= 0 AND booked_rooms <= total_rooms),
    CONSTRAINT fk_room_type_availability_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_room_types_tenant_id ON room_types (tenant_id);

ALTER TABLE "room_types" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "room_types" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "room_types" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE INDEX ix_physical_rooms_tenant_id ON physical_rooms (tenant_id);

ALTER TABLE "physical_rooms" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "physical_rooms" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "physical_rooms" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE INDEX ix_masters_tenant_id ON masters (tenant_id);

ALTER TABLE "masters" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "masters" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "masters" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE INDEX ix_daily_rates_tenant_id ON daily_rates (tenant_id);

ALTER TABLE "daily_rates" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "daily_rates" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "daily_rates" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE INDEX ix_room_blocks_tenant_id ON room_blocks (tenant_id);

ALTER TABLE "room_blocks" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "room_blocks" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "room_blocks" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE INDEX ix_room_type_availability_tenant_id ON room_type_availability (tenant_id);

ALTER TABLE "room_type_availability" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "room_type_availability" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "room_type_availability" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE INDEX ix_room_blocks_room_dates ON room_blocks (tenant_id, room_id, start_date, end_date);

UPDATE alembic_version SET version_num='0003_catalog' WHERE alembic_version.version_num = '0002_identity';

-- Running upgrade 0003_catalog -> 0004_booking

CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE guests (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    name VARCHAR(160) NOT NULL,
    phone VARCHAR(40) NOT NULL,
    email VARCHAR(254) NOT NULL,
    identity_number VARCHAR(80) NOT NULL,
    nationality VARCHAR(80) NOT NULL,
    active BOOLEAN NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_guests PRIMARY KEY (id),
    CONSTRAINT uq_guests_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_guests_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "guests" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "guests" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "guests" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE reservations (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    status VARCHAR(20) NOT NULL,
    check_in DATE NOT NULL,
    check_out DATE NOT NULL,
    source_id VARCHAR(40),
    source_name VARCHAR(160) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    guest_name VARCHAR(160) NOT NULL,
    guest_phone VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    checked_in_at TIMESTAMP WITH TIME ZONE,
    checked_out_at TIMESTAMP WITH TIME ZONE,
    cancelled_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_reservations PRIMARY KEY (id),
    CONSTRAINT fk_reservations_tenant_id_source_id_masters FOREIGN KEY(tenant_id, source_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT ck_reservations_positive_stay CHECK (check_out > check_in),
    CONSTRAINT ck_reservations_status CHECK (status IN ('CONFIRMED','IN_HOUSE','CHECKED_OUT','CANCELLED')),
    CONSTRAINT uq_reservations_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_reservations_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "reservations" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "reservations" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "reservations" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE reservation_rooms (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    reservation_id VARCHAR(40) NOT NULL,
    room_id VARCHAR(40) NOT NULL,
    room_number VARCHAR(40) NOT NULL,
    room_type_id VARCHAR(40) NOT NULL,
    check_in DATE NOT NULL,
    check_out DATE NOT NULL,
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_reservation_rooms PRIMARY KEY (id),
    CONSTRAINT uq_reservation_rooms_booking_room UNIQUE (tenant_id, reservation_id, room_id),
    CONSTRAINT fk_reservation_rooms_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT fk_reservation_rooms_tenant_id_room_id_physical_rooms FOREIGN KEY(tenant_id, room_id) REFERENCES physical_rooms (tenant_id, id),
    CONSTRAINT fk_reservation_rooms_tenant_id_room_type_id_room_types FOREIGN KEY(tenant_id, room_type_id) REFERENCES room_types (tenant_id, id),
    CONSTRAINT ck_reservation_rooms_positive_stay CHECK (check_out > check_in),
    CONSTRAINT uq_reservation_rooms_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_reservation_rooms_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "reservation_rooms" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "reservation_rooms" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "reservation_rooms" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

ALTER TABLE reservation_rooms ADD CONSTRAINT reservation_rooms_no_overlap
        EXCLUDE USING gist (tenant_id WITH =, room_id WITH =,
        daterange(check_in, check_out, '[)') WITH &&) WHERE (active);

CREATE TABLE reservation_guests (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    reservation_id VARCHAR(40) NOT NULL,
    guest_id VARCHAR(40) NOT NULL,
    is_primary BOOLEAN NOT NULL,
    CONSTRAINT pk_reservation_guests PRIMARY KEY (id),
    CONSTRAINT uq_reservation_guests_booking_guest UNIQUE (tenant_id, reservation_id, guest_id),
    CONSTRAINT fk_reservation_guests_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT fk_reservation_guests_tenant_id_guest_id_guests FOREIGN KEY(tenant_id, guest_id) REFERENCES guests (tenant_id, id),
    CONSTRAINT uq_reservation_guests_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_reservation_guests_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "reservation_guests" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "reservation_guests" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "reservation_guests" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE reservation_nights (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    reservation_id VARCHAR(40) NOT NULL,
    room_id VARCHAR(40) NOT NULL,
    room_number VARCHAR(40) NOT NULL,
    date DATE NOT NULL,
    price NUMERIC(19, 4) NOT NULL,
    CONSTRAINT pk_reservation_nights PRIMARY KEY (id),
    CONSTRAINT uq_reservation_nights_booking_room_date UNIQUE (tenant_id, reservation_id, room_id, date),
    CONSTRAINT fk_reservation_nights_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT fk_reservation_nights_tenant_id_room_id_physical_rooms FOREIGN KEY(tenant_id, room_id) REFERENCES physical_rooms (tenant_id, id),
    CONSTRAINT ck_reservation_nights_nonnegative_price CHECK (price >= 0),
    CONSTRAINT uq_reservation_nights_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_reservation_nights_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "reservation_nights" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "reservation_nights" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "reservation_nights" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE charges (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    reservation_id VARCHAR(40) NOT NULL,
    service_id VARCHAR(40),
    description VARCHAR(240) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    quantity NUMERIC(12, 4) NOT NULL,
    unit_price NUMERIC(19, 4) NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_charges PRIMARY KEY (id),
    CONSTRAINT fk_charges_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT fk_charges_tenant_id_service_id_masters FOREIGN KEY(tenant_id, service_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT ck_charges_kind CHECK (kind IN ('service','fee','tax','discount')),
    CONSTRAINT ck_charges_positive_values CHECK (quantity > 0 AND unit_price >= 0),
    CONSTRAINT ck_charges_amount_sign CHECK ((kind = 'discount' AND amount <= 0) OR (kind != 'discount' AND amount >= 0)),
    CONSTRAINT uq_charges_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_charges_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_charges_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

ALTER TABLE "charges" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "charges" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "charges" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE payments (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    reservation_id VARCHAR(40) NOT NULL,
    method_id VARCHAR(40) NOT NULL,
    fund_id VARCHAR(40) NOT NULL,
    method_name VARCHAR(160) NOT NULL,
    fund_name VARCHAR(160) NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    note VARCHAR(500) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_payments PRIMARY KEY (id),
    CONSTRAINT fk_payments_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT fk_payments_tenant_id_method_id_masters FOREIGN KEY(tenant_id, method_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_payments_tenant_id_fund_id_masters FOREIGN KEY(tenant_id, fund_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT ck_payments_positive_amount CHECK (amount > 0),
    CONSTRAINT uq_payments_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_payments_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_payments_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

ALTER TABLE "payments" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "payments" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "payments" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE refunds (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    reservation_id VARCHAR(40) NOT NULL,
    payment_id VARCHAR(40) NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    reason VARCHAR(500) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_refunds PRIMARY KEY (id),
    CONSTRAINT fk_refunds_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT fk_refunds_tenant_id_payment_id_payments FOREIGN KEY(tenant_id, payment_id) REFERENCES payments (tenant_id, id),
    CONSTRAINT ck_refunds_positive_amount CHECK (amount > 0),
    CONSTRAINT uq_refunds_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_refunds_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_refunds_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

ALTER TABLE "refunds" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "refunds" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "refunds" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE ledger_entries (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    reservation_id VARCHAR(40) NOT NULL,
    payment_id VARCHAR(40) NOT NULL,
    refund_id VARCHAR(40),
    fund_id VARCHAR(40) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    description VARCHAR(500) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_ledger_entries PRIMARY KEY (id),
    CONSTRAINT uq_ledger_entries_refund UNIQUE (tenant_id, refund_id),
    CONSTRAINT fk_ledger_entries_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT fk_ledger_entries_tenant_id_payment_id_payments FOREIGN KEY(tenant_id, payment_id) REFERENCES payments (tenant_id, id),
    CONSTRAINT fk_ledger_entries_tenant_id_refund_id_refunds FOREIGN KEY(tenant_id, refund_id) REFERENCES refunds (tenant_id, id),
    CONSTRAINT fk_ledger_entries_tenant_id_fund_id_masters FOREIGN KEY(tenant_id, fund_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT ck_ledger_entries_amount_sign CHECK ((kind = 'payment' AND amount > 0) OR (kind = 'refund' AND amount < 0)),
    CONSTRAINT uq_ledger_entries_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_ledger_entries_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_ledger_entries_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

ALTER TABLE "ledger_entries" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "ledger_entries" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "ledger_entries" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE booking_notes (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    reservation_id VARCHAR(40) NOT NULL,
    text VARCHAR(2000) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_booking_notes PRIMARY KEY (id),
    CONSTRAINT fk_booking_notes_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT uq_booking_notes_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_booking_notes_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_booking_notes_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

ALTER TABLE "booking_notes" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "booking_notes" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "booking_notes" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE idempotency_records (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    key VARCHAR(128) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    response JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_idempotency_records PRIMARY KEY (id),
    CONSTRAINT uq_idempotency_records_key UNIQUE (tenant_id, key),
    CONSTRAINT uq_idempotency_records_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_idempotency_records_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "idempotency_records" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "idempotency_records" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "idempotency_records" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE FUNCTION pms_reject_record_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'This accounting record is append-only' USING ERRCODE = '55000'; END; $$;

CREATE TRIGGER charges_append_only BEFORE UPDATE OR DELETE ON charges FOR EACH ROW EXECUTE FUNCTION pms_reject_record_change();

CREATE TRIGGER payments_append_only BEFORE UPDATE OR DELETE ON payments FOR EACH ROW EXECUTE FUNCTION pms_reject_record_change();

CREATE TRIGGER refunds_append_only BEFORE UPDATE OR DELETE ON refunds FOR EACH ROW EXECUTE FUNCTION pms_reject_record_change();

CREATE TRIGGER ledger_entries_append_only BEFORE UPDATE OR DELETE ON ledger_entries FOR EACH ROW EXECUTE FUNCTION pms_reject_record_change();

CREATE TRIGGER booking_notes_append_only BEFORE UPDATE OR DELETE ON booking_notes FOR EACH ROW EXECUTE FUNCTION pms_reject_record_change();

CREATE TRIGGER idempotency_records_append_only BEFORE UPDATE OR DELETE ON idempotency_records FOR EACH ROW EXECUTE FUNCTION pms_reject_record_change();

CREATE INDEX ix_reservations_tenant_dates ON reservations (tenant_id, check_in, check_out);

CREATE INDEX ix_ledger_entries_tenant_created ON ledger_entries (tenant_id, created_at);

CREATE INDEX ix_booking_notes_reservation ON booking_notes (tenant_id, reservation_id);

UPDATE alembic_version SET version_num='0004_booking' WHERE alembic_version.version_num = '0003_catalog';

-- Running upgrade 0004_booking -> 0005_finance

CREATE TABLE pos_invoices (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    customer_name VARCHAR(160) NOT NULL,
    note VARCHAR(500) NOT NULL,
    status VARCHAR(20) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    total NUMERIC(19, 4) NOT NULL,
    draft_items JSONB NOT NULL,
    reservation_id VARCHAR(40),
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    posted_at TIMESTAMP WITH TIME ZONE,
    cancelled_at TIMESTAMP WITH TIME ZONE,
    cancellation_reason VARCHAR(500) NOT NULL,
    CONSTRAINT pk_pos_invoices PRIMARY KEY (id),
    CONSTRAINT fk_pos_invoices_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT ck_pos_invoices_status CHECK (status IN ('DRAFT','POSTED','CANCELLED')),
    CONSTRAINT ck_pos_invoices_nonnegative_total CHECK (total >= 0),
    CONSTRAINT uq_pos_invoices_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_pos_invoices_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_pos_invoices_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

ALTER TABLE "pos_invoices" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "pos_invoices" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "pos_invoices" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE pos_invoice_items (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    invoice_id VARCHAR(40) NOT NULL,
    service_id VARCHAR(40) NOT NULL,
    charge_id VARCHAR(40),
    description VARCHAR(240) NOT NULL,
    quantity NUMERIC(12, 4) NOT NULL,
    unit_price NUMERIC(19, 4) NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    CONSTRAINT pk_pos_invoice_items PRIMARY KEY (id),
    CONSTRAINT fk_pos_invoice_items_tenant_id_invoice_id_pos_invoices FOREIGN KEY(tenant_id, invoice_id) REFERENCES pos_invoices (tenant_id, id),
    CONSTRAINT fk_pos_invoice_items_tenant_id_service_id_masters FOREIGN KEY(tenant_id, service_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_pos_invoice_items_tenant_id_charge_id_charges FOREIGN KEY(tenant_id, charge_id) REFERENCES charges (tenant_id, id),
    CONSTRAINT uq_pos_invoice_items_charge UNIQUE (tenant_id, charge_id),
    CONSTRAINT ck_pos_invoice_items_values CHECK (quantity > 0 AND unit_price >= 0 AND amount >= 0),
    CONSTRAINT uq_pos_invoice_items_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_pos_invoice_items_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "pos_invoice_items" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "pos_invoice_items" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "pos_invoice_items" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE pos_payments (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    invoice_id VARCHAR(40) NOT NULL,
    method_id VARCHAR(40) NOT NULL,
    fund_id VARCHAR(40) NOT NULL,
    method_name VARCHAR(160) NOT NULL,
    fund_name VARCHAR(160) NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    note VARCHAR(500) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_pos_payments PRIMARY KEY (id),
    CONSTRAINT fk_pos_payments_tenant_id_invoice_id_pos_invoices FOREIGN KEY(tenant_id, invoice_id) REFERENCES pos_invoices (tenant_id, id),
    CONSTRAINT fk_pos_payments_tenant_id_method_id_masters FOREIGN KEY(tenant_id, method_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_pos_payments_tenant_id_fund_id_masters FOREIGN KEY(tenant_id, fund_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT ck_pos_payments_positive_amount CHECK (amount > 0),
    CONSTRAINT uq_pos_payments_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_pos_payments_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_pos_payments_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

ALTER TABLE "pos_payments" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "pos_payments" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "pos_payments" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE pos_refunds (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    invoice_id VARCHAR(40) NOT NULL,
    payment_id VARCHAR(40) NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    reason VARCHAR(500) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_pos_refunds PRIMARY KEY (id),
    CONSTRAINT fk_pos_refunds_tenant_id_invoice_id_pos_invoices FOREIGN KEY(tenant_id, invoice_id) REFERENCES pos_invoices (tenant_id, id),
    CONSTRAINT fk_pos_refunds_tenant_id_payment_id_pos_payments FOREIGN KEY(tenant_id, payment_id) REFERENCES pos_payments (tenant_id, id),
    CONSTRAINT ck_pos_refunds_positive_amount CHECK (amount > 0),
    CONSTRAINT uq_pos_refunds_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_pos_refunds_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_pos_refunds_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

ALTER TABLE "pos_refunds" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "pos_refunds" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "pos_refunds" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE cash_documents (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    fund_id VARCHAR(40) NOT NULL,
    to_fund_id VARCHAR(40),
    fund_name VARCHAR(160) NOT NULL,
    to_fund_name VARCHAR(160),
    amount NUMERIC(19, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    description VARCHAR(500) NOT NULL,
    effective_date DATE NOT NULL,
    reversal_of_id VARCHAR(40),
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_cash_documents PRIMARY KEY (id),
    CONSTRAINT fk_cash_documents_tenant_id_fund_id_masters FOREIGN KEY(tenant_id, fund_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_cash_documents_tenant_id_to_fund_id_masters FOREIGN KEY(tenant_id, to_fund_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_cash_documents_tenant_id_reversal_of_id_cash_documents FOREIGN KEY(tenant_id, reversal_of_id) REFERENCES cash_documents (tenant_id, id),
    CONSTRAINT uq_cash_documents_reversal UNIQUE (tenant_id, reversal_of_id),
    CONSTRAINT ck_cash_documents_kind CHECK (kind IN ('receipt','expense','withdrawal','transfer','opening','reversal')),
    CONSTRAINT ck_cash_documents_amount CHECK (amount >= 0 AND (amount > 0 OR kind = 'opening')),
    CONSTRAINT ck_cash_documents_transfer_funds CHECK ((kind = 'transfer' AND to_fund_id IS NOT NULL AND to_fund_id != fund_id) OR kind != 'transfer'),
    CONSTRAINT uq_cash_documents_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_cash_documents_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_cash_documents_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

ALTER TABLE "cash_documents" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "cash_documents" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "cash_documents" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE UNIQUE INDEX uq_cash_documents_opening ON cash_documents (tenant_id, fund_id, currency) WHERE kind = 'opening';

ALTER TABLE ledger_entries ALTER COLUMN reservation_id DROP NOT NULL;

ALTER TABLE ledger_entries ALTER COLUMN payment_id DROP NOT NULL;

ALTER TABLE ledger_entries ADD COLUMN pos_invoice_id VARCHAR(40);

ALTER TABLE ledger_entries ADD CONSTRAINT fk_ledger_entries_tenant_id_pos_invoice_id_pos_invoices FOREIGN KEY(tenant_id, pos_invoice_id) REFERENCES pos_invoices (tenant_id, id);

ALTER TABLE ledger_entries ADD COLUMN pos_payment_id VARCHAR(40);

ALTER TABLE ledger_entries ADD CONSTRAINT fk_ledger_entries_tenant_id_pos_payment_id_pos_payments FOREIGN KEY(tenant_id, pos_payment_id) REFERENCES pos_payments (tenant_id, id);

ALTER TABLE ledger_entries ADD COLUMN pos_refund_id VARCHAR(40);

ALTER TABLE ledger_entries ADD CONSTRAINT fk_ledger_entries_tenant_id_pos_refund_id_pos_refunds FOREIGN KEY(tenant_id, pos_refund_id) REFERENCES pos_refunds (tenant_id, id);

ALTER TABLE ledger_entries ADD COLUMN cash_document_id VARCHAR(40);

ALTER TABLE ledger_entries ADD CONSTRAINT fk_ledger_entries_tenant_id_cash_document_id_cash_documents FOREIGN KEY(tenant_id, cash_document_id) REFERENCES cash_documents (tenant_id, id);

ALTER TABLE ledger_entries ADD COLUMN reversal_of_id VARCHAR(40);

ALTER TABLE ledger_entries ADD CONSTRAINT fk_ledger_entries_tenant_id_reversal_of_id_ledger_entries FOREIGN KEY(tenant_id, reversal_of_id) REFERENCES ledger_entries (tenant_id, id);

ALTER TABLE ledger_entries ADD COLUMN booked_at DATE;

ALTER TABLE ledger_entries ADD CONSTRAINT uq_ledger_entries_reversal UNIQUE (tenant_id, reversal_of_id);

ALTER TABLE ledger_entries ADD CONSTRAINT uq_ledger_entries_pos_payment UNIQUE (tenant_id, pos_payment_id);

ALTER TABLE ledger_entries ADD CONSTRAINT uq_ledger_entries_pos_refund UNIQUE (tenant_id, pos_refund_id);

ALTER TABLE ledger_entries DROP CONSTRAINT ck_ledger_entries_amount_sign;

ALTER TABLE ledger_entries ADD CONSTRAINT ck_ledger_entries_amount_sign CHECK ((kind IN ('payment','pos_payment','receipt','transfer_in') AND amount > 0) OR (kind IN ('refund','pos_refund','expense','withdrawal','transfer_out') AND amount < 0) OR (kind = 'opening' AND amount >= 0) OR (kind = 'reversal' AND amount != 0));

CREATE TRIGGER pos_invoice_items_append_only BEFORE UPDATE OR DELETE ON pos_invoice_items FOR EACH ROW EXECUTE FUNCTION pms_reject_record_change();

CREATE TRIGGER pos_payments_append_only BEFORE UPDATE OR DELETE ON pos_payments FOR EACH ROW EXECUTE FUNCTION pms_reject_record_change();

CREATE TRIGGER pos_refunds_append_only BEFORE UPDATE OR DELETE ON pos_refunds FOR EACH ROW EXECUTE FUNCTION pms_reject_record_change();

CREATE TRIGGER cash_documents_append_only BEFORE UPDATE OR DELETE ON cash_documents FOR EACH ROW EXECUTE FUNCTION pms_reject_record_change();

CREATE FUNCTION pms_protect_posted_invoice() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN
        IF TG_OP = 'DELETE' THEN
          RAISE EXCEPTION 'Invoice deletion is forbidden' USING ERRCODE='55000';
        END IF;
        IF OLD.status = 'CANCELLED' OR (OLD.status = 'POSTED' AND
           (NEW.status <> 'CANCELLED' OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id OR
            NEW.id IS DISTINCT FROM OLD.id OR NEW.customer_name IS DISTINCT FROM OLD.customer_name OR
            NEW.note IS DISTINCT FROM OLD.note OR NEW.currency IS DISTINCT FROM OLD.currency OR
            NEW.total IS DISTINCT FROM OLD.total OR NEW.draft_items IS DISTINCT FROM OLD.draft_items OR
            NEW.reservation_id IS DISTINCT FROM OLD.reservation_id OR NEW.user_id IS DISTINCT FROM OLD.user_id OR
            NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.posted_at IS DISTINCT FROM OLD.posted_at)) THEN
          RAISE EXCEPTION 'Posted invoice is immutable' USING ERRCODE='55000';
        END IF;
        RETURN NEW;
      END $$;

CREATE TRIGGER pos_invoices_posted_guard BEFORE UPDATE OR DELETE ON pos_invoices FOR EACH ROW EXECUTE FUNCTION pms_protect_posted_invoice();

CREATE INDEX ix_pos_invoices_tenant_created ON pos_invoices (tenant_id, created_at);

CREATE INDEX ix_cash_documents_tenant_created ON cash_documents (tenant_id, created_at);

UPDATE alembic_version SET version_num='0005_finance' WHERE alembic_version.version_num = '0004_booking';

-- Running upgrade 0005_finance -> 0006_housekeeping

ALTER TABLE physical_rooms ADD COLUMN housekeeping_revision INTEGER DEFAULT '0' NOT NULL;

ALTER TABLE physical_rooms ALTER COLUMN housekeeping_revision DROP DEFAULT;

ALTER TABLE physical_rooms DROP CONSTRAINT ck_physical_rooms_valid_condition;

ALTER TABLE physical_rooms ADD CONSTRAINT ck_physical_rooms_valid_condition CHECK (condition IN ('clean','dirty','inspection','maintenance'));

ALTER TABLE physical_rooms ADD CONSTRAINT ck_physical_rooms_housekeeping_revision CHECK (housekeeping_revision >= 0);

CREATE TABLE housekeeping_staff (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    name VARCHAR(160) NOT NULL,
    phone VARCHAR(40) NOT NULL,
    user_id VARCHAR(40),
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_housekeeping_staff PRIMARY KEY (id),
    CONSTRAINT uq_housekeeping_staff_tenant_id_user_id UNIQUE (tenant_id, user_id),
    CONSTRAINT fk_housekeeping_staff_tenant_id_user_id_tenant_users FOREIGN KEY(tenant_id, user_id) REFERENCES tenant_users (tenant_id, user_id),
    CONSTRAINT uq_housekeeping_staff_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_housekeeping_staff_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "housekeeping_staff" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "housekeeping_staff" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "housekeeping_staff" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE housekeeping_shifts (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    staff_id VARCHAR(40) NOT NULL,
    date DATE NOT NULL,
    start_time TIME WITHOUT TIME ZONE NOT NULL,
    end_time TIME WITHOUT TIME ZONE NOT NULL,
    note VARCHAR(500) NOT NULL,
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_housekeeping_shifts PRIMARY KEY (id),
    CONSTRAINT uq_housekeeping_shifts_tenant_id_id_staff_id UNIQUE (tenant_id, id, staff_id),
    CONSTRAINT fk_housekeeping_shifts_tenant_id_staff_id_housekeeping_staff FOREIGN KEY(tenant_id, staff_id) REFERENCES housekeeping_staff (tenant_id, id),
    CONSTRAINT ck_housekeeping_shifts_positive_shift CHECK (end_time > start_time),
    CONSTRAINT uq_housekeeping_shifts_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_housekeeping_shifts_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "housekeeping_shifts" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "housekeeping_shifts" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "housekeeping_shifts" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

ALTER TABLE housekeeping_shifts ADD CONSTRAINT housekeeping_shifts_no_overlap
        EXCLUDE USING gist (tenant_id WITH =, staff_id WITH =,
        tsrange(date + start_time, date + end_time, '[)') WITH &&) WHERE (active);

CREATE TABLE housekeeping_tasks (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    room_id VARCHAR(40) NOT NULL,
    reservation_id VARCHAR(40),
    staff_id VARCHAR(40),
    shift_id VARCHAR(40),
    date DATE NOT NULL,
    kind VARCHAR(20) NOT NULL,
    source_key VARCHAR(160) NOT NULL,
    status VARCHAR(20) NOT NULL,
    note VARCHAR(1000) NOT NULL,
    room_revision INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_housekeeping_tasks PRIMARY KEY (id),
    CONSTRAINT uq_housekeeping_tasks_tenant_id_source_key UNIQUE (tenant_id, source_key),
    CONSTRAINT fk_housekeeping_tasks_tenant_id_room_id_physical_rooms FOREIGN KEY(tenant_id, room_id) REFERENCES physical_rooms (tenant_id, id),
    CONSTRAINT fk_housekeeping_tasks_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT fk_housekeeping_tasks_tenant_id_staff_id_housekeeping_staff FOREIGN KEY(tenant_id, staff_id) REFERENCES housekeeping_staff (tenant_id, id),
    CONSTRAINT fk_housekeeping_tasks_tenant_id_shift_id_staff_id_house_0eb6 FOREIGN KEY(tenant_id, shift_id, staff_id) REFERENCES housekeeping_shifts (tenant_id, id, staff_id),
    CONSTRAINT ck_housekeeping_tasks_kind CHECK (kind IN ('arrival','departure','stayover','dirty','checkout')),
    CONSTRAINT ck_housekeeping_tasks_status CHECK (status IN ('pending','in_progress','inspection','completed','cancelled')),
    CONSTRAINT ck_housekeeping_tasks_positive_revision CHECK (revision > 0 AND room_revision >= 0),
    CONSTRAINT ck_housekeeping_tasks_assigned_shift CHECK (shift_id IS NULL OR staff_id IS NOT NULL),
    CONSTRAINT uq_housekeeping_tasks_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_housekeeping_tasks_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "housekeeping_tasks" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "housekeeping_tasks" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "housekeeping_tasks" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE housekeeping_logs (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    task_id VARCHAR(40),
    room_id VARCHAR(40),
    user_id VARCHAR(40) NOT NULL,
    event VARCHAR(80) NOT NULL,
    details JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_housekeeping_logs PRIMARY KEY (id),
    CONSTRAINT fk_housekeeping_logs_tenant_id_task_id_housekeeping_tasks FOREIGN KEY(tenant_id, task_id) REFERENCES housekeeping_tasks (tenant_id, id),
    CONSTRAINT fk_housekeeping_logs_tenant_id_room_id_physical_rooms FOREIGN KEY(tenant_id, room_id) REFERENCES physical_rooms (tenant_id, id),
    CONSTRAINT uq_housekeeping_logs_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_housekeeping_logs_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_housekeeping_logs_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

ALTER TABLE "housekeeping_logs" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "housekeeping_logs" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "housekeeping_logs" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TRIGGER housekeeping_logs_append_only BEFORE UPDATE OR DELETE ON housekeeping_logs FOR EACH ROW EXECUTE FUNCTION pms_reject_record_change();

CREATE INDEX ix_housekeeping_tasks_tenant_date ON housekeeping_tasks (tenant_id, date);

CREATE INDEX ix_housekeeping_tasks_room_status ON housekeeping_tasks (tenant_id, room_id, status);

CREATE INDEX ix_housekeeping_logs_tenant_created ON housekeeping_logs (tenant_id, created_at);

UPDATE alembic_version SET version_num='0006_housekeeping' WHERE alembic_version.version_num = '0005_finance';

-- Running upgrade 0006_housekeeping -> cdb4bc7d62d0

CREATE TABLE plans (
    id VARCHAR(40) NOT NULL,
    name VARCHAR(100) NOT NULL,
    price NUMERIC(19, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    max_rooms INTEGER,
    features JSONB NOT NULL,
    active BOOLEAN NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_plans PRIMARY KEY (id)
);

CREATE TABLE subscription_history (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    plan_id VARCHAR(40) NOT NULL,
    action VARCHAR(50) NOT NULL,
    amount NUMERIC(19, 4),
    currency VARCHAR(3),
    effective_date TIMESTAMP WITH TIME ZONE NOT NULL,
    end_date TIMESTAMP WITH TIME ZONE,
    user_id VARCHAR(40),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_subscription_history PRIMARY KEY (id),
    CONSTRAINT fk_subscription_history_plan_id_plans FOREIGN KEY(plan_id) REFERENCES plans (id),
    CONSTRAINT fk_subscription_history_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_subscription_history_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE subscriptions (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    plan_id VARCHAR(40) NOT NULL,
    status VARCHAR(20) NOT NULL,
    start_date TIMESTAMP WITH TIME ZONE NOT NULL,
    end_date TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_subscriptions PRIMARY KEY (id),
    CONSTRAINT ck_subscriptions_status CHECK (status IN ('active','expired','cancelled')),
    CONSTRAINT fk_subscriptions_plan_id_plans FOREIGN KEY(plan_id) REFERENCES plans (id),
    CONSTRAINT fk_subscriptions_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT uq_subscriptions_tenant_id UNIQUE (tenant_id)
);

UPDATE alembic_version SET version_num='cdb4bc7d62d0' WHERE alembic_version.version_num = '0006_housekeeping';

-- Running upgrade cdb4bc7d62d0 -> 0007_subscription_controls

ALTER TABLE plans ADD COLUMN code VARCHAR(12);

ALTER TABLE plans ADD COLUMN price_year NUMERIC(19, 4);

ALTER TABLE plans ADD COLUMN max_users INTEGER;

ALTER TABLE subscription_history ADD COLUMN plan_name VARCHAR(100);

ALTER TABLE subscription_history ADD COLUMN plan_code VARCHAR(12);

ALTER TABLE subscription_history ADD COLUMN previous_plan_id VARCHAR(40);

ALTER TABLE subscription_history ADD COLUMN cycle VARCHAR(12);

ALTER TABLE subscription_history ADD COLUMN status VARCHAR(20);

ALTER TABLE subscription_history ADD CONSTRAINT fk_subscription_history_previous_plan_id_plans FOREIGN KEY(previous_plan_id) REFERENCES plans (id);

ALTER TABLE plans ADD CONSTRAINT ck_plans_commercial_code CHECK (code IS NULL OR code IN ('FREE','PRO')) NOT VALID;

ALTER TABLE plans ADD CONSTRAINT ck_plans_finite_price CHECK (price >= 0 AND price < 'Infinity'::numeric) NOT VALID;

ALTER TABLE plans ADD CONSTRAINT ck_plans_finite_year_price CHECK (price_year IS NULL OR (price_year >= 0 AND price_year < 'Infinity'::numeric)) NOT VALID;

ALTER TABLE plans ADD CONSTRAINT ck_plans_positive_room_limit CHECK (max_rooms IS NULL OR max_rooms > 0) NOT VALID;

ALTER TABLE plans ADD CONSTRAINT ck_plans_positive_user_limit CHECK (max_users IS NULL OR max_users > 0) NOT VALID;

CREATE UNIQUE INDEX uq_plans_active_code ON plans (code) WHERE active AND code IS NOT NULL;

ALTER TABLE "subscriptions" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "subscriptions" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "subscriptions" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

ALTER TABLE "subscription_history" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "subscription_history" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "subscription_history" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "subscription_history" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

CREATE INDEX ix_subscription_history_tenant_created ON subscription_history (tenant_id, created_at);

DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM plans) THEN INSERT INTO plans
                (id,code,name,price,price_year,currency,max_rooms,max_users,features,active,created_at)
                VALUES ('plan-free','FREE','Miễn Phí','0','0','VND',30,5,CAST('{"DASHBOARD": true, "ROOM_DIAGRAM": true, "RESERVATION_VIEW": true, "RESERVATION_CREATE": true, "TAPE_CHART": true, "ARI_MANAGEMENT": true, "HOUSEKEEPING": true, "POS_SALES": true, "CASHBOOK": true, "REPORTS_BASIC": true, "OTA_SYNC": false, "REPORTS_ADVANCED": false, "INVENTORY_WAREHOUSE": false, "MULTI_CURRENCY": false, "VOUCHER_PROMO": false, "API_EXTERNAL": false}' AS jsonb),true,CURRENT_TIMESTAMP); INSERT INTO plans
                (id,code,name,price,price_year,currency,max_rooms,max_users,features,active,created_at)
                VALUES ('plan-pro','PRO','Chuyên Nghiệp','2500000','25000000','VND',NULL,NULL,CAST('{"DASHBOARD": true, "ROOM_DIAGRAM": true, "RESERVATION_VIEW": true, "RESERVATION_CREATE": true, "TAPE_CHART": true, "ARI_MANAGEMENT": true, "HOUSEKEEPING": true, "POS_SALES": true, "CASHBOOK": true, "REPORTS_BASIC": true, "OTA_SYNC": true, "REPORTS_ADVANCED": true, "INVENTORY_WAREHOUSE": true, "MULTI_CURRENCY": true, "VOUCHER_PROMO": true, "API_EXTERNAL": true}' AS jsonb),true,CURRENT_TIMESTAMP); END IF; END $$;

UPDATE alembic_version SET version_num='0007_subscription_controls' WHERE alembic_version.version_num = 'cdb4bc7d62d0';

-- Running upgrade 0007_subscription_controls -> 0008_inventory

CREATE TABLE inventory_controls (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    opening_locked BOOLEAN NOT NULL,
    last_date DATE,
    CONSTRAINT pk_inventory_controls PRIMARY KEY (id),
    CONSTRAINT uq_inventory_controls_tenant_id UNIQUE (tenant_id),
    CONSTRAINT uq_inventory_controls_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_inventory_controls_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "inventory_controls" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "inventory_controls" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "inventory_controls" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE inventory_documents (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    date DATE NOT NULL,
    warehouse_id VARCHAR(40) NOT NULL,
    to_warehouse_id VARCHAR(40),
    warehouse_name VARCHAR(160) NOT NULL,
    to_warehouse_name VARCHAR(160),
    supplier_id VARCHAR(40),
    supplier_name VARCHAR(160),
    currency VARCHAR(3) NOT NULL,
    note VARCHAR(500) NOT NULL,
    input_lines JSONB NOT NULL,
    reversal_of_id VARCHAR(40),
    pos_invoice_id VARCHAR(40),
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_inventory_documents PRIMARY KEY (id),
    CONSTRAINT fk_inventory_documents_tenant_id_warehouse_id_masters FOREIGN KEY(tenant_id, warehouse_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_inventory_documents_tenant_id_to_warehouse_id_masters FOREIGN KEY(tenant_id, to_warehouse_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_inventory_documents_tenant_id_supplier_id_masters FOREIGN KEY(tenant_id, supplier_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_inventory_documents_tenant_id_reversal_of_id_invento_f738 FOREIGN KEY(tenant_id, reversal_of_id) REFERENCES inventory_documents (tenant_id, id),
    CONSTRAINT fk_inventory_documents_tenant_id_pos_invoice_id_pos_invoices FOREIGN KEY(tenant_id, pos_invoice_id) REFERENCES pos_invoices (tenant_id, id),
    CONSTRAINT uq_inventory_documents_reversal UNIQUE (tenant_id, reversal_of_id),
    CONSTRAINT ck_inventory_documents_kind CHECK (kind IN ('opening','receipt','issue','transfer','count','reversal','pos_issue','pos_return')),
    CONSTRAINT ck_inventory_documents_transfer CHECK (kind != 'transfer' OR (to_warehouse_id IS NOT NULL AND to_warehouse_id != warehouse_id)),
    CONSTRAINT uq_inventory_documents_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_inventory_documents_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_inventory_documents_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

ALTER TABLE "inventory_documents" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "inventory_documents" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "inventory_documents" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE UNIQUE INDEX uq_inventory_documents_opening ON inventory_documents (tenant_id) WHERE kind = 'opening';

CREATE TABLE stock_balances (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    warehouse_id VARCHAR(40) NOT NULL,
    item_id VARCHAR(40) NOT NULL,
    quantity NUMERIC(19, 4) NOT NULL,
    cost_value NUMERIC(38, 8) NOT NULL,
    version INTEGER NOT NULL,
    CONSTRAINT pk_stock_balances PRIMARY KEY (id),
    CONSTRAINT fk_stock_balances_tenant_id_warehouse_id_masters FOREIGN KEY(tenant_id, warehouse_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_stock_balances_tenant_id_item_id_masters FOREIGN KEY(tenant_id, item_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT uq_stock_balances_pair UNIQUE (tenant_id, warehouse_id, item_id),
    CONSTRAINT ck_stock_balances_nonnegative CHECK (quantity >= 0 AND quantity < 'Infinity'::numeric AND cost_value >= 0 AND cost_value < 'Infinity'::numeric AND version >= 0),
    CONSTRAINT ck_stock_balances_zero_quantity_value CHECK (quantity != 0 OR cost_value = 0),
    CONSTRAINT uq_stock_balances_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_stock_balances_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "stock_balances" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "stock_balances" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "stock_balances" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE stock_movements (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    document_id VARCHAR(40) NOT NULL,
    warehouse_id VARCHAR(40) NOT NULL,
    warehouse_name VARCHAR(160) NOT NULL,
    item_id VARCHAR(40) NOT NULL,
    item_name VARCHAR(160) NOT NULL,
    sku VARCHAR(80) NOT NULL,
    unit VARCHAR(80) NOT NULL,
    quantity NUMERIC(19, 4) NOT NULL,
    unit_cost NUMERIC(19, 4) NOT NULL,
    cost_value NUMERIC(38, 8) NOT NULL,
    origin_movement_id VARCHAR(40),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_stock_movements PRIMARY KEY (id),
    CONSTRAINT fk_stock_movements_tenant_id_document_id_inventory_documents FOREIGN KEY(tenant_id, document_id) REFERENCES inventory_documents (tenant_id, id),
    CONSTRAINT fk_stock_movements_tenant_id_warehouse_id_masters FOREIGN KEY(tenant_id, warehouse_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_stock_movements_tenant_id_item_id_masters FOREIGN KEY(tenant_id, item_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_stock_movements_tenant_id_origin_movement_id_stock_movements FOREIGN KEY(tenant_id, origin_movement_id) REFERENCES stock_movements (tenant_id, id),
    CONSTRAINT ck_stock_movements_unit_cost CHECK (unit_cost >= 0 AND unit_cost < 'Infinity'::numeric),
    CONSTRAINT ck_stock_movements_sign CHECK ((quantity > 0 AND cost_value >= 0) OR (quantity < 0 AND cost_value <= 0)),
    CONSTRAINT uq_stock_movements_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_stock_movements_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "stock_movements" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "stock_movements" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "stock_movements" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE service_stock_links (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    service_id VARCHAR(40) NOT NULL,
    warehouse_id VARCHAR(40) NOT NULL,
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_service_stock_links PRIMARY KEY (id),
    CONSTRAINT fk_service_stock_links_tenant_id_service_id_masters FOREIGN KEY(tenant_id, service_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_service_stock_links_tenant_id_warehouse_id_masters FOREIGN KEY(tenant_id, warehouse_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT uq_service_stock_links_service UNIQUE (tenant_id, service_id),
    CONSTRAINT uq_service_stock_links_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_service_stock_links_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "service_stock_links" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "service_stock_links" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "service_stock_links" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE service_stock_ingredients (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    link_id VARCHAR(40) NOT NULL,
    item_id VARCHAR(40) NOT NULL,
    quantity NUMERIC(19, 4) NOT NULL,
    CONSTRAINT pk_service_stock_ingredients PRIMARY KEY (id),
    CONSTRAINT fk_service_stock_ingredients_tenant_id_item_id_masters FOREIGN KEY(tenant_id, item_id) REFERENCES masters (tenant_id, id),
    CONSTRAINT fk_service_stock_ingredients_tenant_id_link_id_service__8967 FOREIGN KEY(tenant_id, link_id) REFERENCES service_stock_links (tenant_id, id),
    CONSTRAINT uq_service_stock_ingredients_item UNIQUE (tenant_id, link_id, item_id),
    CONSTRAINT ck_service_stock_ingredients_positive_quantity CHECK (quantity > 0 AND quantity < 'Infinity'::numeric),
    CONSTRAINT uq_service_stock_ingredients_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_service_stock_ingredients_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "service_stock_ingredients" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "service_stock_ingredients" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "service_stock_ingredients" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "inventory_documents" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "stock_movements" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

CREATE INDEX ix_inventory_documents_tenant_date ON inventory_documents (tenant_id, date);

CREATE INDEX ix_stock_movements_pair ON stock_movements (tenant_id, warehouse_id, item_id);

CREATE UNIQUE INDEX uq_masters_item_sku ON masters (tenant_id, upper(data->>'sku')) WHERE catalog = 'items' AND coalesce(data->>'sku','') <> '';

CREATE UNIQUE INDEX uq_masters_default_warehouse ON masters (tenant_id) WHERE catalog = 'warehouses' AND active AND data->>'isDefault' = 'true';

CREATE FUNCTION pms_protect_opening_lock() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN IF OLD.opening_locked AND NOT NEW.opening_locked THEN
      RAISE EXCEPTION 'Opening stock is permanently locked' USING ERRCODE='55000'; END IF; RETURN NEW; END $$;

CREATE TRIGGER inventory_opening_lock BEFORE UPDATE ON inventory_controls FOR EACH ROW EXECUTE FUNCTION pms_protect_opening_lock();

UPDATE alembic_version SET version_num='0008_inventory' WHERE alembic_version.version_num = '0007_subscription_controls';

-- Running upgrade 0008_inventory -> 0009_pricing

CREATE TABLE pricing_rules (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    name VARCHAR(160) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    room_type_id VARCHAR(40),
    priority INTEGER NOT NULL,
    config JSONB NOT NULL,
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_pricing_rules PRIMARY KEY (id),
    CONSTRAINT fk_pricing_rules_tenant_id_room_type_id_room_types FOREIGN KEY(tenant_id, room_type_id) REFERENCES room_types (tenant_id, id),
    CONSTRAINT ck_pricing_rules_kind CHECK (kind IN ('weekend','los')),
    CONSTRAINT ck_pricing_rules_priority CHECK (priority BETWEEN 0 AND 1000),
    CONSTRAINT uq_pricing_rules_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_pricing_rules_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "pricing_rules" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "pricing_rules" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "pricing_rules" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE pricing_promotions (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    name VARCHAR(160) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    config JSONB NOT NULL,
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_pricing_promotions PRIMARY KEY (id),
    CONSTRAINT ck_pricing_promotions_kind CHECK (kind IN ('earlybird','lastminute','staypay')),
    CONSTRAINT uq_pricing_promotions_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_pricing_promotions_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "pricing_promotions" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "pricing_promotions" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "pricing_promotions" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE pricing_vouchers (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    name VARCHAR(160) NOT NULL,
    code VARCHAR(40) NOT NULL,
    discount_type VARCHAR(20) NOT NULL,
    value NUMERIC(19, 4) NOT NULL,
    config JSONB NOT NULL,
    usage_limit INTEGER,
    used_count INTEGER NOT NULL,
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_pricing_vouchers PRIMARY KEY (id),
    CONSTRAINT uq_pricing_vouchers_code UNIQUE (tenant_id, code),
    CONSTRAINT ck_pricing_vouchers_discount_type CHECK (discount_type IN ('percent','fixed')),
    CONSTRAINT ck_pricing_vouchers_value CHECK (value >= 0 AND (discount_type != 'percent' OR value <= 100)),
    CONSTRAINT ck_pricing_vouchers_usage CHECK (used_count >= 0 AND (usage_limit IS NULL OR usage_limit >= used_count AND usage_limit > 0)),
    CONSTRAINT uq_pricing_vouchers_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_pricing_vouchers_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "pricing_vouchers" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "pricing_vouchers" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "pricing_vouchers" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE voucher_redemptions (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    voucher_id VARCHAR(40) NOT NULL,
    reservation_id VARCHAR(40) NOT NULL,
    discount NUMERIC(19, 4) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_voucher_redemptions PRIMARY KEY (id),
    CONSTRAINT fk_voucher_redemptions_tenant_id_voucher_id_pricing_vouchers FOREIGN KEY(tenant_id, voucher_id) REFERENCES pricing_vouchers (tenant_id, id),
    CONSTRAINT fk_voucher_redemptions_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT uq_voucher_redemptions_reservation UNIQUE (tenant_id, reservation_id),
    CONSTRAINT ck_voucher_redemptions_discount CHECK (discount >= 0),
    CONSTRAINT uq_voucher_redemptions_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_voucher_redemptions_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "voucher_redemptions" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "voucher_redemptions" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "voucher_redemptions" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "voucher_redemptions" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

CREATE TABLE exchange_rates (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    base_currency VARCHAR(3) NOT NULL,
    rate NUMERIC(19, 8) NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_exchange_rates PRIMARY KEY (id),
    CONSTRAINT uq_exchange_rates_currency UNIQUE (tenant_id, currency),
    CONSTRAINT ck_exchange_rates_currencies CHECK (currency IN ('VND','USD') AND base_currency IN ('VND','USD')),
    CONSTRAINT ck_exchange_rates_rate CHECK (rate > 0),
    CONSTRAINT uq_exchange_rates_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_exchange_rates_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "exchange_rates" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "exchange_rates" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "exchange_rates" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

SELECT set_config('app.is_system', 'true', true);

ALTER TABLE reservations ADD COLUMN base_currency VARCHAR(3);

ALTER TABLE reservations ADD COLUMN exchange_rate NUMERIC(19, 8);

ALTER TABLE reservations ADD COLUMN base_amount NUMERIC(19, 4);

ALTER TABLE "reservations" DISABLE TRIGGER USER;

UPDATE reservations r SET base_currency=currency, exchange_rate=1, base_amount=(SELECT coalesce(sum(price),0) FROM reservation_nights n WHERE n.tenant_id=r.tenant_id AND n.reservation_id=r.id);

ALTER TABLE "reservations" ENABLE TRIGGER USER;

ALTER TABLE reservations ALTER COLUMN base_currency SET NOT NULL;

ALTER TABLE reservations ALTER COLUMN exchange_rate SET NOT NULL;

ALTER TABLE reservations ALTER COLUMN base_amount SET NOT NULL;

ALTER TABLE reservations ADD CONSTRAINT ck_reservations_fx_snapshot CHECK (base_currency IN ('VND','USD') AND exchange_rate > 0);

ALTER TABLE reservation_nights ADD COLUMN base_currency VARCHAR(3);

ALTER TABLE reservation_nights ADD COLUMN exchange_rate NUMERIC(19, 8);

ALTER TABLE reservation_nights ADD COLUMN base_amount NUMERIC(19, 4);

ALTER TABLE "reservation_nights" DISABLE TRIGGER USER;

UPDATE reservation_nights n SET base_currency=r.currency, exchange_rate=1, base_amount=n.price FROM reservations r WHERE n.tenant_id=r.tenant_id AND n.reservation_id=r.id;

ALTER TABLE "reservation_nights" ENABLE TRIGGER USER;

ALTER TABLE reservation_nights ALTER COLUMN base_currency SET NOT NULL;

ALTER TABLE reservation_nights ALTER COLUMN exchange_rate SET NOT NULL;

ALTER TABLE reservation_nights ALTER COLUMN base_amount SET NOT NULL;

ALTER TABLE reservation_nights ADD CONSTRAINT ck_reservation_nights_fx_snapshot CHECK (base_currency IN ('VND','USD') AND exchange_rate > 0);

ALTER TABLE charges ADD COLUMN base_currency VARCHAR(3);

ALTER TABLE charges ADD COLUMN exchange_rate NUMERIC(19, 8);

ALTER TABLE charges ADD COLUMN base_amount NUMERIC(19, 4);

ALTER TABLE "charges" DISABLE TRIGGER USER;

UPDATE "charges" SET base_currency=currency, exchange_rate=1, base_amount=amount;

ALTER TABLE "charges" ENABLE TRIGGER USER;

ALTER TABLE charges ALTER COLUMN base_currency SET NOT NULL;

ALTER TABLE charges ALTER COLUMN exchange_rate SET NOT NULL;

ALTER TABLE charges ALTER COLUMN base_amount SET NOT NULL;

ALTER TABLE charges ADD CONSTRAINT ck_charges_fx_snapshot CHECK (base_currency IN ('VND','USD') AND exchange_rate > 0);

ALTER TABLE payments ADD COLUMN base_currency VARCHAR(3);

ALTER TABLE payments ADD COLUMN exchange_rate NUMERIC(19, 8);

ALTER TABLE payments ADD COLUMN base_amount NUMERIC(19, 4);

ALTER TABLE "payments" DISABLE TRIGGER USER;

UPDATE "payments" SET base_currency=currency, exchange_rate=1, base_amount=amount;

ALTER TABLE "payments" ENABLE TRIGGER USER;

ALTER TABLE payments ALTER COLUMN base_currency SET NOT NULL;

ALTER TABLE payments ALTER COLUMN exchange_rate SET NOT NULL;

ALTER TABLE payments ALTER COLUMN base_amount SET NOT NULL;

ALTER TABLE payments ADD CONSTRAINT ck_payments_fx_snapshot CHECK (base_currency IN ('VND','USD') AND exchange_rate > 0);

ALTER TABLE refunds ADD COLUMN base_currency VARCHAR(3);

ALTER TABLE refunds ADD COLUMN exchange_rate NUMERIC(19, 8);

ALTER TABLE refunds ADD COLUMN base_amount NUMERIC(19, 4);

ALTER TABLE "refunds" DISABLE TRIGGER USER;

UPDATE "refunds" SET base_currency=currency, exchange_rate=1, base_amount=amount;

ALTER TABLE "refunds" ENABLE TRIGGER USER;

ALTER TABLE refunds ALTER COLUMN base_currency SET NOT NULL;

ALTER TABLE refunds ALTER COLUMN exchange_rate SET NOT NULL;

ALTER TABLE refunds ALTER COLUMN base_amount SET NOT NULL;

ALTER TABLE refunds ADD CONSTRAINT ck_refunds_fx_snapshot CHECK (base_currency IN ('VND','USD') AND exchange_rate > 0);

ALTER TABLE ledger_entries ADD COLUMN base_currency VARCHAR(3);

ALTER TABLE ledger_entries ADD COLUMN exchange_rate NUMERIC(19, 8);

ALTER TABLE ledger_entries ADD COLUMN base_amount NUMERIC(19, 4);

ALTER TABLE "ledger_entries" DISABLE TRIGGER USER;

UPDATE "ledger_entries" SET base_currency=currency, exchange_rate=1, base_amount=amount;

ALTER TABLE "ledger_entries" ENABLE TRIGGER USER;

ALTER TABLE ledger_entries ALTER COLUMN base_currency SET NOT NULL;

ALTER TABLE ledger_entries ALTER COLUMN exchange_rate SET NOT NULL;

ALTER TABLE ledger_entries ALTER COLUMN base_amount SET NOT NULL;

ALTER TABLE ledger_entries ADD CONSTRAINT ck_ledger_entries_fx_snapshot CHECK (base_currency IN ('VND','USD') AND exchange_rate > 0);

ALTER TABLE pos_invoices ADD COLUMN base_currency VARCHAR(3);

ALTER TABLE pos_invoices ADD COLUMN exchange_rate NUMERIC(19, 8);

ALTER TABLE pos_invoices ADD COLUMN base_amount NUMERIC(19, 4);

ALTER TABLE "pos_invoices" DISABLE TRIGGER USER;

UPDATE "pos_invoices" SET base_currency=currency, exchange_rate=1, base_amount=total;

ALTER TABLE "pos_invoices" ENABLE TRIGGER USER;

ALTER TABLE pos_invoices ALTER COLUMN base_currency SET NOT NULL;

ALTER TABLE pos_invoices ALTER COLUMN exchange_rate SET NOT NULL;

ALTER TABLE pos_invoices ALTER COLUMN base_amount SET NOT NULL;

ALTER TABLE pos_invoices ADD CONSTRAINT ck_pos_invoices_fx_snapshot CHECK (base_currency IN ('VND','USD') AND exchange_rate > 0);

ALTER TABLE pos_invoice_items ADD COLUMN base_currency VARCHAR(3);

ALTER TABLE pos_invoice_items ADD COLUMN exchange_rate NUMERIC(19, 8);

ALTER TABLE pos_invoice_items ADD COLUMN base_amount NUMERIC(19, 4);

ALTER TABLE "pos_invoice_items" DISABLE TRIGGER USER;

UPDATE pos_invoice_items i SET base_currency=p.currency, exchange_rate=1, base_amount=i.amount FROM pos_invoices p WHERE i.tenant_id=p.tenant_id AND i.invoice_id=p.id;

ALTER TABLE "pos_invoice_items" ENABLE TRIGGER USER;

ALTER TABLE pos_invoice_items ALTER COLUMN base_currency SET NOT NULL;

ALTER TABLE pos_invoice_items ALTER COLUMN exchange_rate SET NOT NULL;

ALTER TABLE pos_invoice_items ALTER COLUMN base_amount SET NOT NULL;

ALTER TABLE pos_invoice_items ADD CONSTRAINT ck_pos_invoice_items_fx_snapshot CHECK (base_currency IN ('VND','USD') AND exchange_rate > 0);

ALTER TABLE pos_payments ADD COLUMN base_currency VARCHAR(3);

ALTER TABLE pos_payments ADD COLUMN exchange_rate NUMERIC(19, 8);

ALTER TABLE pos_payments ADD COLUMN base_amount NUMERIC(19, 4);

ALTER TABLE "pos_payments" DISABLE TRIGGER USER;

UPDATE "pos_payments" SET base_currency=currency, exchange_rate=1, base_amount=amount;

ALTER TABLE "pos_payments" ENABLE TRIGGER USER;

ALTER TABLE pos_payments ALTER COLUMN base_currency SET NOT NULL;

ALTER TABLE pos_payments ALTER COLUMN exchange_rate SET NOT NULL;

ALTER TABLE pos_payments ALTER COLUMN base_amount SET NOT NULL;

ALTER TABLE pos_payments ADD CONSTRAINT ck_pos_payments_fx_snapshot CHECK (base_currency IN ('VND','USD') AND exchange_rate > 0);

ALTER TABLE pos_refunds ADD COLUMN base_currency VARCHAR(3);

ALTER TABLE pos_refunds ADD COLUMN exchange_rate NUMERIC(19, 8);

ALTER TABLE pos_refunds ADD COLUMN base_amount NUMERIC(19, 4);

ALTER TABLE "pos_refunds" DISABLE TRIGGER USER;

UPDATE "pos_refunds" SET base_currency=currency, exchange_rate=1, base_amount=amount;

ALTER TABLE "pos_refunds" ENABLE TRIGGER USER;

ALTER TABLE pos_refunds ALTER COLUMN base_currency SET NOT NULL;

ALTER TABLE pos_refunds ALTER COLUMN exchange_rate SET NOT NULL;

ALTER TABLE pos_refunds ALTER COLUMN base_amount SET NOT NULL;

ALTER TABLE pos_refunds ADD CONSTRAINT ck_pos_refunds_fx_snapshot CHECK (base_currency IN ('VND','USD') AND exchange_rate > 0);

ALTER TABLE cash_documents ADD COLUMN base_currency VARCHAR(3);

ALTER TABLE cash_documents ADD COLUMN exchange_rate NUMERIC(19, 8);

ALTER TABLE cash_documents ADD COLUMN base_amount NUMERIC(19, 4);

ALTER TABLE "cash_documents" DISABLE TRIGGER USER;

UPDATE "cash_documents" SET base_currency=currency, exchange_rate=1, base_amount=amount;

ALTER TABLE "cash_documents" ENABLE TRIGGER USER;

ALTER TABLE cash_documents ALTER COLUMN base_currency SET NOT NULL;

ALTER TABLE cash_documents ALTER COLUMN exchange_rate SET NOT NULL;

ALTER TABLE cash_documents ALTER COLUMN base_amount SET NOT NULL;

ALTER TABLE cash_documents ADD CONSTRAINT ck_cash_documents_fx_snapshot CHECK (base_currency IN ('VND','USD') AND exchange_rate > 0);

ALTER TABLE reservations ADD COLUMN pricing_snapshot JSONB;

UPDATE reservations SET pricing_snapshot=jsonb_build_object('version',0,'rules','[]'::jsonb,'discount',NULL);

ALTER TABLE reservations ALTER COLUMN pricing_snapshot SET NOT NULL;

UPDATE alembic_version SET version_num='0009_pricing' WHERE alembic_version.version_num = '0008_inventory';

-- Running upgrade 0009_pricing -> 0010_channels

CREATE TABLE channel_connections (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    environment VARCHAR(12) NOT NULL,
    property_id VARCHAR(36) NOT NULL,
    credential_ref VARCHAR(120) NOT NULL,
    webhook_secret_ref VARCHAR(120) NOT NULL,
    actor_id VARCHAR(40) NOT NULL,
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_channel_connections PRIMARY KEY (id),
    CONSTRAINT uq_channel_connections_tenant_id UNIQUE (tenant_id),
    CONSTRAINT uq_channel_connections_environment_property_id UNIQUE (environment, property_id),
    CONSTRAINT ck_channel_connections_environment CHECK (environment IN ('staging','production')),
    CONSTRAINT uq_channel_connections_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_channel_connections_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_channel_connections_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id)
);

ALTER TABLE "channel_connections" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "channel_connections" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "channel_connections" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE channel_mappings (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    room_type_id VARCHAR(40) NOT NULL,
    remote_room_type_id VARCHAR(36) NOT NULL,
    remote_rate_plan_id VARCHAR(36) NOT NULL,
    active BOOLEAN NOT NULL,
    CONSTRAINT pk_channel_mappings PRIMARY KEY (id),
    CONSTRAINT uq_channel_mappings_tenant_id_room_type_id UNIQUE (tenant_id, room_type_id),
    CONSTRAINT uq_channel_mappings_tenant_id_remote_room_type_id UNIQUE (tenant_id, remote_room_type_id),
    CONSTRAINT uq_channel_mappings_tenant_id_remote_rate_plan_id UNIQUE (tenant_id, remote_rate_plan_id),
    CONSTRAINT fk_channel_mappings_tenant_id_room_type_id_room_types FOREIGN KEY(tenant_id, room_type_id) REFERENCES room_types (tenant_id, id),
    CONSTRAINT uq_channel_mappings_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_channel_mappings_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "channel_mappings" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "channel_mappings" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "channel_mappings" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE channel_jobs (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    actor_id VARCHAR(40) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    dedupe_key VARCHAR(100),
    payload JSONB NOT NULL,
    status VARCHAR(12) NOT NULL,
    attempts INTEGER NOT NULL,
    error_code VARCHAR(80),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    available_at TIMESTAMP WITH TIME ZONE NOT NULL,
    completed_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_channel_jobs PRIMARY KEY (id),
    CONSTRAINT uq_channel_jobs_tenant_id_dedupe_key UNIQUE (tenant_id, dedupe_key),
    CONSTRAINT ck_channel_jobs_kind CHECK (kind IN ('push_ari','pull_bookings','ack_revision')),
    CONSTRAINT ck_channel_jobs_status CHECK (status IN ('queued','processing','succeeded','failed')),
    CONSTRAINT ck_channel_jobs_attempts CHECK (attempts >= 0),
    CONSTRAINT uq_channel_jobs_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_channel_jobs_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_channel_jobs_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id)
);

ALTER TABLE "channel_jobs" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "channel_jobs" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "channel_jobs" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE INDEX ix_channel_jobs_ready ON channel_jobs (tenant_id, status, available_at);

CREATE TABLE channel_bookings (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    booking_id VARCHAR(36) NOT NULL,
    reservation_id VARCHAR(40) NOT NULL,
    latest_revision_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_channel_bookings PRIMARY KEY (id),
    CONSTRAINT uq_channel_bookings_tenant_id_booking_id UNIQUE (tenant_id, booking_id),
    CONSTRAINT uq_channel_bookings_tenant_id_reservation_id UNIQUE (tenant_id, reservation_id),
    CONSTRAINT fk_channel_bookings_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT uq_channel_bookings_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_channel_bookings_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "channel_bookings" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "channel_bookings" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "channel_bookings" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE channel_revisions (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    revision_id VARCHAR(36) NOT NULL,
    booking_id VARCHAR(36) NOT NULL,
    reservation_id VARCHAR(40),
    outcome VARCHAR(12) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_channel_revisions PRIMARY KEY (id),
    CONSTRAINT uq_channel_revisions_tenant_id_revision_id UNIQUE (tenant_id, revision_id),
    CONSTRAINT fk_channel_revisions_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT ck_channel_revisions_outcome CHECK (outcome IN ('imported','stale')),
    CONSTRAINT uq_channel_revisions_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_channel_revisions_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "channel_revisions" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "channel_revisions" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "channel_revisions" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "channel_revisions" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

UPDATE alembic_version SET version_num='0010_channels' WHERE alembic_version.version_num = '0009_pricing';

-- Running upgrade 0010_channels -> 0011_notifications

ALTER TABLE audit_logs ADD CONSTRAINT uq_audit_logs_tenant_id_id UNIQUE (tenant_id, id);

CREATE TABLE notification_settings (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    event_code VARCHAR(40) NOT NULL,
    roles JSON NOT NULL,
    CONSTRAINT pk_notification_settings PRIMARY KEY (id),
    CONSTRAINT uq_notification_settings_tenant_id_event_code UNIQUE (tenant_id, event_code),
    CONSTRAINT fk_notification_settings_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "notification_settings" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "notification_settings" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "notification_settings" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE TABLE notifications (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    source_id VARCHAR(40) NOT NULL,
    recipient_user_id VARCHAR(40) NOT NULL,
    event_code VARCHAR(40) NOT NULL,
    title VARCHAR(160) NOT NULL,
    body VARCHAR(500) NOT NULL,
    entity_type VARCHAR(60) NOT NULL,
    entity_id VARCHAR(80) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    read_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_notifications PRIMARY KEY (id),
    CONSTRAINT fk_notifications_tenant_id_source_id_audit_logs FOREIGN KEY(tenant_id, source_id) REFERENCES audit_logs (tenant_id, id),
    CONSTRAINT fk_notifications_tenant_id_recipient_user_id_tenant_users FOREIGN KEY(tenant_id, recipient_user_id) REFERENCES tenant_users (tenant_id, user_id),
    CONSTRAINT uq_notifications_tenant_id_source_id_recipient_user_id UNIQUE (tenant_id, source_id, recipient_user_id),
    CONSTRAINT fk_notifications_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_notifications_inbox ON notifications (tenant_id, recipient_user_id, created_at, id);

ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;

ALTER TABLE notifications FORCE ROW LEVEL SECURITY;

CREATE POLICY own_inbox ON notifications FOR SELECT USING ((tenant_id = nullif(current_setting('app.tenant_id', true),'') AND recipient_user_id = nullif(current_setting('app.user_id',true),'')) OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE POLICY own_read ON notifications FOR UPDATE USING ((tenant_id = nullif(current_setting('app.tenant_id', true),'') AND recipient_user_id = nullif(current_setting('app.user_id',true),'')) OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK ((tenant_id = nullif(current_setting('app.tenant_id', true),'') AND recipient_user_id = nullif(current_setting('app.user_id',true),'')) OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE POLICY tenant_delivery ON notifications FOR INSERT WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

UPDATE alembic_version SET version_num='0011_notifications' WHERE alembic_version.version_num = '0010_channels';

-- Running upgrade 0011_notifications -> 0012_manager_features

CREATE TABLE feature_controls (
    code VARCHAR(40) NOT NULL,
    enabled_global BOOLEAN NOT NULL,
    CONSTRAINT pk_feature_controls PRIMARY KEY (code),
    CONSTRAINT ck_feature_controls_known_code CHECK (code IN ('DASHBOARD','ROOM_DIAGRAM','RESERVATION_VIEW','RESERVATION_CREATE',
'TAPE_CHART','ARI_MANAGEMENT','HOUSEKEEPING','POS_SALES','CASHBOOK','REPORTS_BASIC','OTA_SYNC',
'REPORTS_ADVANCED','INVENTORY_WAREHOUSE','MULTI_CURRENCY','VOUCHER_PROMO','API_EXTERNAL'))
);

CREATE TABLE tenant_feature_overrides (
    tenant_id VARCHAR(40) NOT NULL,
    code VARCHAR(40) NOT NULL,
    enabled BOOLEAN NOT NULL,
    is_trial BOOLEAN NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE,
    notes VARCHAR(1000) NOT NULL,
    granted_by VARCHAR(40) NOT NULL,
    granted_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_tenant_feature_overrides PRIMARY KEY (tenant_id, code),
    CONSTRAINT ck_tenant_feature_overrides_known_code CHECK (code IN ('DASHBOARD','ROOM_DIAGRAM','RESERVATION_VIEW','RESERVATION_CREATE',
'TAPE_CHART','ARI_MANAGEMENT','HOUSEKEEPING','POS_SALES','CASHBOOK','REPORTS_BASIC','OTA_SYNC',
'REPORTS_ADVANCED','INVENTORY_WAREHOUSE','MULTI_CURRENCY','VOUCHER_PROMO','API_EXTERNAL')),
    CONSTRAINT ck_tenant_feature_overrides_bounded_trial CHECK (NOT is_trial OR (enabled AND expires_at IS NOT NULL)),
    CONSTRAINT fk_tenant_feature_overrides_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_tenant_feature_overrides_granted_by_users FOREIGN KEY(granted_by) REFERENCES users (id)
);

ALTER TABLE feature_controls ENABLE ROW LEVEL SECURITY;

ALTER TABLE feature_controls FORCE ROW LEVEL SECURITY;

ALTER TABLE tenant_feature_overrides ENABLE ROW LEVEL SECURITY;

ALTER TABLE tenant_feature_overrides FORCE ROW LEVEL SECURITY;

CREATE POLICY feature_read ON feature_controls FOR SELECT USING (true);

CREATE POLICY feature_admin ON feature_controls USING (coalesce(current_setting('app.is_system', true),'') = 'true' AND EXISTS (SELECT 1 FROM users
        WHERE id=nullif(current_setting('app.user_id',true),'')
        AND active AND global_role='SUPER_ADMIN')) WITH CHECK (coalesce(current_setting('app.is_system', true),'') = 'true' AND EXISTS (SELECT 1 FROM users
        WHERE id=nullif(current_setting('app.user_id',true),'')
        AND active AND global_role='SUPER_ADMIN'));

CREATE POLICY override_read ON tenant_feature_overrides FOR SELECT USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE POLICY override_insert ON tenant_feature_overrides FOR INSERT  WITH CHECK (coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE POLICY override_update ON tenant_feature_overrides FOR UPDATE USING (coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE POLICY override_delete ON tenant_feature_overrides FOR DELETE USING (coalesce(current_setting('app.is_system', true),'') = 'true');

UPDATE alembic_version SET version_num='0012_manager_features' WHERE alembic_version.version_num = '0011_notifications';

-- Running upgrade 0012_manager_features -> 0013_manager_billing

CREATE TABLE saas_invoices (
    id VARCHAR(40) NOT NULL,
    number BIGINT GENERATED BY DEFAULT AS IDENTITY,
    tenant_id VARCHAR(40) NOT NULL,
    description VARCHAR(500) NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    due_date DATE,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    voided_at TIMESTAMP WITH TIME ZONE,
    voided_by VARCHAR(40),
    void_reason VARCHAR(1000),
    CONSTRAINT pk_saas_invoices PRIMARY KEY (id),
    CONSTRAINT uq_saas_invoices_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT ck_saas_invoices_positive_amount CHECK (amount > 0 AND amount <= 999999999999999.9999),
    CONSTRAINT ck_saas_invoices_currency CHECK (currency IN ('VND','USD')),
    CONSTRAINT ck_saas_invoices_description CHECK (length(trim(description)) > 0),
    CONSTRAINT ck_saas_invoices_void_details CHECK ((voided_at IS NULL AND voided_by IS NULL AND void_reason IS NULL) OR (voided_at IS NOT NULL AND voided_by IS NOT NULL AND void_reason IS NOT NULL AND length(trim(void_reason)) > 0)),
    CONSTRAINT uq_saas_invoices_number UNIQUE (number),
    CONSTRAINT fk_saas_invoices_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_saas_invoices_user_id_users FOREIGN KEY(user_id) REFERENCES users (id),
    CONSTRAINT fk_saas_invoices_voided_by_users FOREIGN KEY(voided_by) REFERENCES users (id)
);

CREATE INDEX ix_saas_invoices_tenant_created ON saas_invoices (tenant_id, created_at);

CREATE INDEX ix_saas_invoices_created ON saas_invoices (created_at);

CREATE TABLE saas_payments (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    invoice_id VARCHAR(40) NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    method VARCHAR(12) NOT NULL,
    reference VARCHAR(160) NOT NULL,
    note VARCHAR(1000) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_saas_payments PRIMARY KEY (id),
    CONSTRAINT fk_saas_payments_tenant_id_invoice_id_saas_invoices FOREIGN KEY(tenant_id, invoice_id) REFERENCES saas_invoices (tenant_id, id),
    CONSTRAINT ck_saas_payments_positive_amount CHECK (amount > 0 AND amount <= 999999999999999.9999),
    CONSTRAINT ck_saas_payments_method CHECK (method IN ('bank','cash')),
    CONSTRAINT fk_saas_payments_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_saas_payments_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_saas_payments_invoice ON saas_payments (tenant_id, invoice_id);

CREATE INDEX ix_saas_payments_created ON saas_payments (created_at);

CREATE TABLE saas_idempotency_records (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    key VARCHAR(128) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    response JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_saas_idempotency_records PRIMARY KEY (id),
    CONSTRAINT uq_saas_idempotency_records_tenant_id_key UNIQUE (tenant_id, key),
    CONSTRAINT fk_saas_idempotency_records_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "saas_invoices" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "saas_invoices" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "saas_invoices" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

DROP POLICY tenant_scope ON saas_invoices;

CREATE POLICY system_scope ON saas_invoices USING (coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (coalesce(current_setting('app.is_system', true),'') = 'true');

ALTER TABLE "saas_payments" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "saas_payments" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "saas_payments" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

DROP POLICY tenant_scope ON saas_payments;

CREATE POLICY system_scope ON saas_payments USING (coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (coalesce(current_setting('app.is_system', true),'') = 'true');

ALTER TABLE "saas_idempotency_records" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "saas_idempotency_records" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "saas_idempotency_records" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

DROP POLICY tenant_scope ON saas_idempotency_records;

CREATE POLICY system_scope ON saas_idempotency_records USING (coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "saas_payments" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "saas_idempotency_records" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

CREATE FUNCTION pms_saas_payment_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE invoice_total numeric; voided timestamptz; paid numeric;
        BEGIN
            SELECT amount,voided_at INTO invoice_total,voided FROM saas_invoices
                WHERE tenant_id=NEW.tenant_id AND id=NEW.invoice_id FOR UPDATE;
            IF NOT FOUND OR voided IS NOT NULL THEN
                RAISE EXCEPTION 'Invoice is unavailable or void' USING ERRCODE='23514';
            END IF;
            SELECT coalesce(sum(amount),0) INTO paid FROM saas_payments
                WHERE tenant_id=NEW.tenant_id AND invoice_id=NEW.invoice_id;
            IF paid + NEW.amount > invoice_total THEN
                RAISE EXCEPTION 'Payment exceeds invoice balance' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END $$;

CREATE TRIGGER saas_payment_balance BEFORE INSERT ON saas_payments
        FOR EACH ROW EXECUTE FUNCTION pms_saas_payment_guard();

CREATE FUNCTION pms_saas_invoice_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Invoice history is immutable' USING ERRCODE='42501';
            END IF;
            IF ROW(NEW.id,NEW.number,NEW.tenant_id,NEW.description,NEW.amount,NEW.currency,
                   NEW.due_date,NEW.user_id,NEW.created_at) IS DISTINCT FROM
               ROW(OLD.id,OLD.number,OLD.tenant_id,OLD.description,OLD.amount,OLD.currency,
                   OLD.due_date,OLD.user_id,OLD.created_at)
               OR OLD.voided_at IS NOT NULL OR NEW.voided_at IS NULL THEN
                RAISE EXCEPTION 'Invoice history is immutable' USING ERRCODE='42501';
            END IF;
            IF EXISTS (SELECT 1 FROM saas_payments WHERE tenant_id=OLD.tenant_id AND invoice_id=OLD.id) THEN
                RAISE EXCEPTION 'Paid invoice cannot be voided' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END $$;

CREATE TRIGGER saas_invoice_immutable BEFORE UPDATE OR DELETE ON saas_invoices
        FOR EACH ROW EXECUTE FUNCTION pms_saas_invoice_guard();

UPDATE alembic_version SET version_num='0013_manager_billing' WHERE alembic_version.version_num = '0012_manager_features';

-- Running upgrade 0013_manager_billing -> 0014_manager_customers

CREATE TABLE tenant_client_profiles (
    tenant_id VARCHAR(40) NOT NULL,
    contact_name VARCHAR(160),
    contact_email VARCHAR(254),
    contact_phone VARCHAR(40),
    address VARCHAR(500),
    city VARCHAR(160),
    tax_id VARCHAR(40),
    domain VARCHAR(253),
    customer_notes VARCHAR(4000),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_tenant_client_profiles PRIMARY KEY (tenant_id),
    CONSTRAINT fk_tenant_client_profiles_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE tenant_client_profiles ENABLE ROW LEVEL SECURITY;

ALTER TABLE tenant_client_profiles FORCE ROW LEVEL SECURITY;

CREATE POLICY system_clients ON tenant_client_profiles USING (coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (coalesce(current_setting('app.is_system', true),'') = 'true');

UPDATE alembic_version SET version_num='0014_manager_customers' WHERE alembic_version.version_num = '0013_manager_billing';

-- Running upgrade 0014_manager_customers -> 0015_plan_room_limits

SELECT set_config('app.is_system','true',true);

ALTER TABLE plans ADD COLUMN deleted BOOLEAN DEFAULT false NOT NULL;

ALTER TABLE plans DROP CONSTRAINT ck_plans_commercial_code;

ALTER TABLE plans ADD CONSTRAINT ck_plans_commercial_code CHECK (code IS NULL OR code ~ '^[A-Z][A-Z0-9_]{0,11}$') NOT VALID;

ALTER TABLE subscriptions ADD COLUMN room_count INTEGER;

UPDATE subscriptions s SET room_count = GREATEST(
        1,
        (SELECT count(*)::integer FROM physical_rooms r
            WHERE r.tenant_id=s.tenant_id AND r.active),
        COALESCE(p.max_rooms, CASE WHEN p.code='FREE' OR (p.code IS NULL AND
            (lower(p.name) LIKE '%free%' OR lower(p.name) LIKE '%miễn phí%'
                OR lower(p.name) LIKE '%mien phi%')) THEN 30 ELSE 1 END)
        ) FROM plans p WHERE p.id=s.plan_id;

ALTER TABLE subscriptions ALTER COLUMN room_count SET NOT NULL;

ALTER TABLE subscriptions ADD CONSTRAINT ck_subscriptions_positive_room_count CHECK (room_count > 0);

ALTER TABLE subscription_history ADD COLUMN room_count INTEGER;

ALTER TABLE subscription_history ADD CONSTRAINT ck_subscription_history_positive_room_count CHECK (room_count IS NULL OR room_count > 0);

UPDATE alembic_version SET version_num='0015_plan_room_limits' WHERE alembic_version.version_num = '0014_manager_customers';

-- Running upgrade 0015_plan_room_limits -> 0016_room_type_codes

ALTER TABLE room_types ADD COLUMN code VARCHAR(40);

ALTER TABLE room_types ADD CONSTRAINT uq_room_types_tenant_code UNIQUE (tenant_id, code);

ALTER TABLE room_types ADD CONSTRAINT ck_room_types_valid_code CHECK (code IS NULL OR (code = btrim(code) AND length(code) > 0));

SELECT set_config('app.is_system','true',true);

UPDATE alembic_version SET version_num='0016_room_type_codes' WHERE alembic_version.version_num = '0015_plan_room_limits';

-- Running upgrade 0012_manager_features -> 0013_channel_credentials

ALTER TABLE channel_connections ADD COLUMN secrets_ciphertext TEXT;

ALTER TABLE channel_connections ADD COLUMN verified_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE channel_connections ADD COLUMN webhook_id VARCHAR(36);

ALTER TABLE channel_jobs DROP CONSTRAINT ck_channel_jobs_kind;

ALTER TABLE channel_jobs ADD CONSTRAINT ck_channel_jobs_kind CHECK (kind IN ('push_ari','pull_bookings','ack_revision','setup_webhook'));

INSERT INTO alembic_version (version_num) VALUES ('0013_channel_credentials') RETURNING alembic_version.version_num;

-- Running upgrade 0013_channel_credentials, 0014_manager_customers -> 0015_merge_ota_manager

UPDATE alembic_version SET version_num='0015_merge_ota_manager' WHERE alembic_version.version_num = '0013_channel_credentials';

-- Running upgrade 0015_merge_ota_manager, 0016_room_type_codes -> 0017_merge_catalog_channels

DELETE FROM alembic_version WHERE alembic_version.version_num = '0015_merge_ota_manager';

UPDATE alembic_version SET version_num='0017_merge_catalog_channels' WHERE alembic_version.version_num = '0016_room_type_codes';

-- Running upgrade 0017_merge_catalog_channels -> 0018_channel_mapping_lifecycle

ALTER TABLE channel_mappings ADD COLUMN used_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE channel_mappings ADD COLUMN published_ranges JSONB DEFAULT '[]'::jsonb NOT NULL;

ALTER TABLE channel_mappings ADD COLUMN pause_requested BOOLEAN DEFAULT false NOT NULL;

ALTER TABLE channel_jobs DROP CONSTRAINT ck_channel_jobs_kind;

ALTER TABLE channel_jobs ADD CONSTRAINT ck_channel_jobs_kind CHECK (kind IN ('push_ari','pull_bookings','ack_revision','setup_webhook','pause_mapping'));

SELECT set_config('app.is_system','true',true);

UPDATE channel_mappings m SET used_at = CURRENT_TIMESTAMP
        WHERE EXISTS (
            SELECT 1 FROM channel_jobs j WHERE j.tenant_id = m.tenant_id
            AND j.kind = 'push_ari'
            AND (j.status IN ('queued','processing','succeeded') OR j.attempts > 0)
        ) OR EXISTS (
            SELECT 1 FROM channel_bookings b JOIN reservation_rooms r
            ON r.tenant_id = b.tenant_id AND r.reservation_id = b.reservation_id
            WHERE b.tenant_id = m.tenant_id AND r.room_type_id = m.room_type_id
        );

UPDATE channel_mappings m SET published_ranges = COALESCE((
            SELECT jsonb_agg(DISTINCT windows.value) FROM (
                SELECT jsonb_build_object(
                    'start', j.payload->>'start', 'end', j.payload->>'end'
                ) AS value FROM channel_jobs j WHERE j.tenant_id = m.tenant_id
                AND j.kind = 'push_ari'
                AND j.payload->>'start' ~ '^\d{4}-\d{2}-\d{2}$'
                AND j.payload->>'end' ~ '^\d{4}-\d{2}-\d{2}$'
                UNION ALL
                SELECT jsonb_build_object('start', r.check_in::text, 'end', r.check_out::text)
                FROM channel_bookings b JOIN reservation_rooms r
                ON r.tenant_id = b.tenant_id AND r.reservation_id = b.reservation_id
                WHERE b.tenant_id = m.tenant_id AND r.room_type_id = m.room_type_id
            ) windows
        ), '[]'::jsonb) WHERE m.used_at IS NOT NULL;

UPDATE alembic_version SET version_num='0018_channel_mapping_lifecycle' WHERE alembic_version.version_num = '0017_merge_catalog_channels';

-- Running upgrade 0018_channel_mapping_lifecycle -> 0019_self_service_audit

CREATE POLICY self_service_audit ON audit_logs FOR INSERT WITH CHECK (
      tenant_id IS NULL
      AND user_id = nullif(current_setting('app.user_id', true), '')
      AND entity_type = 'user' AND entity_id = user_id
      AND event IN ('profile.updated', 'sessions.revoked')
    );

UPDATE alembic_version SET version_num='0019_self_service_audit' WHERE alembic_version.version_num = '0018_channel_mapping_lifecycle';

-- Running upgrade 0018_channel_mapping_lifecycle -> 0019_cash_categories

ALTER TABLE cash_documents ADD COLUMN category_id VARCHAR(40);

ALTER TABLE cash_documents ADD COLUMN category_name VARCHAR(160);

ALTER TABLE cash_documents ADD COLUMN category_type VARCHAR(7);

ALTER TABLE cash_documents ADD CONSTRAINT fk_cash_documents_tenant_id_category_id_masters FOREIGN KEY(tenant_id, category_id) REFERENCES masters (tenant_id, id);

ALTER TABLE cash_documents ADD CONSTRAINT ck_cash_documents_category_snapshot CHECK ((category_id IS NULL AND category_name IS NULL AND category_type IS NULL) OR (category_id IS NOT NULL AND category_name IS NOT NULL AND length(btrim(category_name)) > 0 AND category_type IS NOT NULL AND ((kind = 'receipt' AND category_type = 'INCOME') OR (kind = 'expense' AND category_type = 'EXPENSE') OR (kind = 'reversal' AND category_type IN ('INCOME','EXPENSE')))));

INSERT INTO alembic_version (version_num) VALUES ('0019_cash_categories') RETURNING alembic_version.version_num;

-- Running upgrade 0019_cash_categories -> 0020_no_show

ALTER TABLE reservations ADD COLUMN no_show_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE reservations DROP CONSTRAINT ck_reservations_status;

ALTER TABLE reservations ADD CONSTRAINT ck_reservations_status CHECK (status IN ('CONFIRMED','IN_HOUSE','CHECKED_OUT','CANCELLED','NO_SHOW'));

UPDATE alembic_version SET version_num='0020_no_show' WHERE alembic_version.version_num = '0019_cash_categories';

-- Running upgrade 0020_no_show -> 0021_booking_commissions

CREATE TABLE commission_settlements (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    reservation_id VARCHAR(40) NOT NULL,
    source_id VARCHAR(40),
    source_name VARCHAR(160) NOT NULL,
    percent NUMERIC(7, 4) NOT NULL,
    room_net NUMERIC(19, 4) NOT NULL,
    base_room_net NUMERIC(19, 4) NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    base_amount NUMERIC(19, 4) NOT NULL,
    base_currency VARCHAR(3) NOT NULL,
    exchange_rate NUMERIC(19, 8) NOT NULL,
    business_date DATE NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_commission_settlements PRIMARY KEY (id),
    CONSTRAINT uq_commission_settlements_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT uq_commission_settlements_tenant_id_reservation_id UNIQUE (tenant_id, reservation_id),
    CONSTRAINT fk_commission_settlements_tenant_id_reservation_id_reservations FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT ck_commission_settlements_percent CHECK (percent BETWEEN 0 AND 100),
    CONSTRAINT ck_commission_settlements_nonnegative_amounts CHECK (room_net >= 0 AND base_room_net >= 0 AND amount >= 0 AND base_amount >= 0),
    CONSTRAINT ck_commission_settlements_currency_snapshot CHECK (currency IN ('VND','USD') AND base_currency IN ('VND','USD') AND exchange_rate > 0),
    CONSTRAINT fk_commission_settlements_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_commission_settlements_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE commission_payouts (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    commission_id VARCHAR(40) NOT NULL,
    cash_document_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_commission_payouts PRIMARY KEY (id),
    CONSTRAINT uq_commission_payouts_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT uq_commission_payouts_tenant_id_cash_document_id UNIQUE (tenant_id, cash_document_id),
    CONSTRAINT fk_commission_payouts_tenant_id_commission_id_commissio_bc79 FOREIGN KEY(tenant_id, commission_id) REFERENCES commission_settlements (tenant_id, id),
    CONSTRAINT fk_commission_payouts_tenant_id_cash_document_id_cash_documents FOREIGN KEY(tenant_id, cash_document_id) REFERENCES cash_documents (tenant_id, id),
    CONSTRAINT fk_commission_payouts_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "commission_settlements" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "commission_settlements" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "commission_settlements" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "commission_settlements" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

ALTER TABLE "commission_payouts" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "commission_payouts" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "commission_payouts" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "commission_payouts" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

UPDATE alembic_version SET version_num='0021_booking_commissions' WHERE alembic_version.version_num = '0020_no_show';

-- Running upgrade 0021_booking_commissions, 0019_self_service_audit -> 0022_merge_client_settings

DELETE FROM alembic_version WHERE alembic_version.version_num = '0021_booking_commissions';

UPDATE alembic_version SET version_num='0022_merge_client_settings' WHERE alembic_version.version_num = '0019_self_service_audit';

-- Running upgrade 0022_merge_client_settings -> 0023_channel_ari_pacing

ALTER TABLE channel_connections ADD COLUMN ari_available_at TIMESTAMP WITH TIME ZONE;

UPDATE alembic_version SET version_num='0023_channel_ari_pacing' WHERE alembic_version.version_num = '0022_merge_client_settings';

-- Running upgrade 0023_channel_ari_pacing -> 0024_channel_booking_reviews

SELECT set_config('app.is_system','true',true);

ALTER TABLE channel_bookings ALTER COLUMN reservation_id DROP NOT NULL;

ALTER TABLE channel_bookings ADD COLUMN latest_revision_id VARCHAR(36);

ALTER TABLE channel_bookings ADD COLUMN latest_status VARCHAR(12) DEFAULT 'new' NOT NULL;

UPDATE channel_bookings AS cb SET latest_status = 'cancelled'
        FROM reservations AS r WHERE r.tenant_id = cb.tenant_id
        AND r.id = cb.reservation_id AND r.status = 'CANCELLED';

ALTER TABLE channel_bookings ADD CONSTRAINT ck_channel_bookings_latest_status CHECK (latest_status IN ('new','modified','cancelled'));

CREATE TABLE channel_booking_reviews (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    revision_id VARCHAR(36) NOT NULL,
    booking_id VARCHAR(36) NOT NULL,
    provider_status VARCHAR(12) NOT NULL,
    revision_at TIMESTAMP WITH TIME ZONE NOT NULL,
    error_code VARCHAR(80) NOT NULL,
    details JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    resolved_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_channel_booking_reviews PRIMARY KEY (id),
    CONSTRAINT uq_channel_booking_reviews_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT uq_channel_booking_reviews_tenant_id_revision_id UNIQUE (tenant_id, revision_id),
    CONSTRAINT fk_channel_booking_reviews_tenant_id_booking_id_channel_f48f FOREIGN KEY(tenant_id, booking_id) REFERENCES channel_bookings (tenant_id, booking_id),
    CONSTRAINT ck_channel_booking_reviews_provider_status CHECK (provider_status IN ('new','modified','cancelled')),
    CONSTRAINT fk_channel_booking_reviews_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "channel_booking_reviews" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "channel_booking_reviews" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "channel_booking_reviews" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE INDEX ix_channel_booking_reviews_pending ON channel_booking_reviews (tenant_id, resolved_at, created_at);

ALTER TABLE channel_jobs DROP CONSTRAINT ck_channel_jobs_status;

ALTER TABLE channel_jobs ADD CONSTRAINT ck_channel_jobs_status CHECK (status IN ('queued','processing','succeeded','failed','needs_review'));

ALTER TABLE channel_revisions DROP CONSTRAINT ck_channel_revisions_outcome;

ALTER TABLE channel_revisions ADD CONSTRAINT ck_channel_revisions_outcome CHECK (outcome IN ('imported','stale','cancelled'));

UPDATE alembic_version SET version_num='0024_channel_booking_reviews' WHERE alembic_version.version_num = '0023_channel_ari_pacing';

-- Running upgrade 0024_channel_booking_reviews -> 0025_channel_cancel_verify

ALTER TABLE channel_bookings ADD COLUMN cancellation_verified_at TIMESTAMP WITH TIME ZONE;

UPDATE alembic_version SET version_num='0025_channel_cancel_verify' WHERE alembic_version.version_num = '0024_channel_booking_reviews';

-- Running upgrade 0025_channel_cancel_verify -> 0026_booking_versions

ALTER TABLE reservations ADD COLUMN version INTEGER DEFAULT '1' NOT NULL;

ALTER TABLE reservations ADD CONSTRAINT ck_reservations_ck_reservations_positive_version CHECK (version > 0);

CREATE FUNCTION pms_booking_version() RETURNS trigger
        LANGUAGE plpgsql AS $$ BEGIN
          NEW.version := OLD.version + 1;
          RETURN NEW;
        END $$;

CREATE TRIGGER booking_version BEFORE UPDATE ON reservations
        FOR EACH ROW EXECUTE FUNCTION pms_booking_version();

CREATE FUNCTION pms_guest_booking_versions() RETURNS trigger
        LANGUAGE plpgsql AS $$ BEGIN
          IF ROW(NEW.name,NEW.phone,NEW.email,NEW.identity_number,NEW.nationality,NEW.active)
             IS DISTINCT FROM
             ROW(OLD.name,OLD.phone,OLD.email,OLD.identity_number,OLD.nationality,OLD.active) THEN
            UPDATE reservations SET version=version+1
            WHERE tenant_id=NEW.tenant_id AND id IN (
              SELECT reservation_id FROM reservation_guests
              WHERE tenant_id=NEW.tenant_id AND guest_id=NEW.id
            );
          END IF;
          RETURN NEW;
        END $$;

CREATE TRIGGER guest_booking_versions AFTER UPDATE ON guests
        FOR EACH ROW EXECUTE FUNCTION pms_guest_booking_versions();

UPDATE alembic_version SET version_num='0026_booking_versions' WHERE alembic_version.version_num = '0025_channel_cancel_verify';

-- Running upgrade 0026_booking_versions -> 0027_worker_health

CREATE TABLE worker_heartbeats (
    worker_key VARCHAR(80) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    tenant_id VARCHAR(40),
    interval_seconds INTEGER NOT NULL,
    last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL,
    last_success_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_worker_heartbeats PRIMARY KEY (worker_key),
    CONSTRAINT ck_worker_heartbeats_kind CHECK (kind IN ('channels','housekeeping')),
    CONSTRAINT ck_worker_heartbeats_interval CHECK (interval_seconds BETWEEN 5 AND 86400)
);

ALTER TABLE worker_heartbeats ENABLE ROW LEVEL SECURITY;

ALTER TABLE worker_heartbeats FORCE ROW LEVEL SECURITY;

CREATE POLICY system_scope ON worker_heartbeats USING (coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (coalesce(current_setting('app.is_system', true),'') = 'true');

UPDATE alembic_version SET version_num='0027_worker_health' WHERE alembic_version.version_num = '0026_booking_versions';

-- Running upgrade 0027_worker_health -> 0028_day_reconciliation

CREATE TABLE day_reconciliations (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    business_date DATE NOT NULL,
    timezone VARCHAR(80) NOT NULL,
    actor_id VARCHAR(40) NOT NULL,
    actor_name VARCHAR(160) NOT NULL,
    note VARCHAR(1000) NOT NULL,
    snapshot JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_day_reconciliations PRIMARY KEY (id),
    CONSTRAINT uq_day_reconciliations_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_day_reconciliations_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_day_reconciliations_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id)
);

CREATE INDEX ix_day_reconciliations_tenant_day ON day_reconciliations (tenant_id, business_date, created_at);

ALTER TABLE "day_reconciliations" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "day_reconciliations" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "day_reconciliations" USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "day_reconciliations" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

UPDATE alembic_version SET version_num='0028_day_reconciliation' WHERE alembic_version.version_num = '0027_worker_health';

-- Running upgrade 0028_day_reconciliation -> 0029_channel_dirty_ari

ALTER TABLE channel_connections ADD COLUMN pending_ari_start DATE;

ALTER TABLE channel_connections ADD COLUMN pending_ari_end DATE;

ALTER TABLE channel_connections ADD COLUMN pending_ari_since TIMESTAMP WITH TIME ZONE;

ALTER TABLE channel_connections ADD CONSTRAINT ck_channel_connections_pending_ari_range CHECK ((pending_ari_start IS NULL AND pending_ari_end IS NULL AND pending_ari_since IS NULL) OR (pending_ari_start IS NOT NULL AND pending_ari_end IS NOT NULL AND pending_ari_end > pending_ari_start AND pending_ari_since IS NOT NULL));

UPDATE alembic_version SET version_num='0029_channel_dirty_ari' WHERE alembic_version.version_num = '0028_day_reconciliation';

-- Running upgrade 0029_channel_dirty_ari -> 0030_stay_changes

ALTER TABLE reservation_nights ADD COLUMN room_type_id VARCHAR(40);

SELECT set_config('app.is_system','true',true);

UPDATE reservation_nights AS night SET room_type_id=room.room_type_id
        FROM reservation_rooms AS room WHERE night.tenant_id=room.tenant_id
        AND night.reservation_id=room.reservation_id AND night.room_id=room.room_id;

UPDATE reservation_nights AS night SET room_type_id=room.room_type_id
        FROM physical_rooms AS room WHERE night.tenant_id=room.tenant_id
        AND night.room_id=room.id AND night.room_type_id IS NULL;

ALTER TABLE reservation_nights ALTER COLUMN room_type_id SET NOT NULL;

ALTER TABLE reservation_nights ADD CONSTRAINT fk_reservation_nights_type FOREIGN KEY(tenant_id, room_type_id) REFERENCES room_types (tenant_id, id);

UPDATE alembic_version SET version_num='0030_stay_changes' WHERE alembic_version.version_num = '0029_channel_dirty_ari';

-- Running upgrade 0030_stay_changes -> 0031_channel_onboarding

ALTER TABLE channel_connections ADD COLUMN inventory_revision VARCHAR(40) DEFAULT gen_random_uuid()::text NOT NULL;

ALTER TABLE channel_connections ADD COLUMN inventory_reconciled_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE channel_jobs DROP CONSTRAINT ck_channel_jobs_kind;

ALTER TABLE channel_jobs ADD CONSTRAINT ck_channel_jobs_kind CHECK (kind IN ('push_ari','pull_bookings','ack_revision','setup_webhook','pause_mapping','load_bookings'));

UPDATE alembic_version SET version_num='0031_channel_onboarding' WHERE alembic_version.version_num = '0030_stay_changes';

-- Running upgrade 0031_channel_onboarding -> 0032_room_locations

ALTER TABLE physical_rooms ADD COLUMN floor VARCHAR(120);

ALTER TABLE physical_rooms ADD CONSTRAINT ck_physical_rooms_valid_floor CHECK (floor IS NULL OR (floor = btrim(floor) AND length(floor) > 0));

ALTER TABLE physical_rooms ADD COLUMN area VARCHAR(120);

ALTER TABLE physical_rooms ADD CONSTRAINT ck_physical_rooms_valid_area CHECK (area IS NULL OR (area = btrim(area) AND length(area) > 0));

UPDATE alembic_version SET version_num='0032_room_locations' WHERE alembic_version.version_num = '0031_channel_onboarding';

-- Running upgrade 0031_channel_onboarding -> 0032_channel_job_history

CREATE INDEX ix_channel_jobs_history ON channel_jobs (tenant_id, created_at, id);

CREATE INDEX ix_channel_jobs_revision ON channel_jobs (tenant_id, (payload ->> 'revisionId'));

INSERT INTO alembic_version (version_num) VALUES ('0032_channel_job_history') RETURNING alembic_version.version_num;

-- Running upgrade 0032_channel_job_history, 0032_room_locations -> 0033_merge_room_history

DELETE FROM alembic_version WHERE alembic_version.version_num = '0032_channel_job_history';

UPDATE alembic_version SET version_num='0033_merge_room_history' WHERE alembic_version.version_num = '0032_room_locations';

-- Running upgrade 0033_merge_room_history -> 0034_pms_tenant_authorization

DROP POLICY tenant_scope ON "booking_notes";

CREATE POLICY tenant_scope ON "booking_notes" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=booking_notes.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=booking_notes.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "cash_documents";

CREATE POLICY tenant_scope ON "cash_documents" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=cash_documents.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=cash_documents.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "channel_booking_reviews";

CREATE POLICY tenant_scope ON "channel_booking_reviews" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_booking_reviews.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_booking_reviews.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "channel_bookings";

CREATE POLICY tenant_scope ON "channel_bookings" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_bookings.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_bookings.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "channel_connections";

CREATE POLICY tenant_scope ON "channel_connections" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_connections.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_connections.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "channel_jobs";

CREATE POLICY tenant_scope ON "channel_jobs" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_jobs.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_jobs.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "channel_mappings";

CREATE POLICY tenant_scope ON "channel_mappings" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_mappings.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_mappings.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "channel_revisions";

CREATE POLICY tenant_scope ON "channel_revisions" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_revisions.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_revisions.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "charges";

CREATE POLICY tenant_scope ON "charges" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=charges.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=charges.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "commission_payouts";

CREATE POLICY tenant_scope ON "commission_payouts" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=commission_payouts.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=commission_payouts.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "commission_settlements";

CREATE POLICY tenant_scope ON "commission_settlements" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=commission_settlements.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=commission_settlements.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "daily_rates";

CREATE POLICY tenant_scope ON "daily_rates" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=daily_rates.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=daily_rates.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "day_reconciliations";

CREATE POLICY tenant_scope ON "day_reconciliations" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=day_reconciliations.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=day_reconciliations.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "exchange_rates";

CREATE POLICY tenant_scope ON "exchange_rates" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=exchange_rates.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=exchange_rates.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "guests";

CREATE POLICY tenant_scope ON "guests" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=guests.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=guests.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "housekeeping_logs";

CREATE POLICY tenant_scope ON "housekeeping_logs" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=housekeeping_logs.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=housekeeping_logs.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "housekeeping_shifts";

CREATE POLICY tenant_scope ON "housekeeping_shifts" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=housekeeping_shifts.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=housekeeping_shifts.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "housekeeping_staff";

CREATE POLICY tenant_scope ON "housekeeping_staff" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=housekeeping_staff.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=housekeeping_staff.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "housekeeping_tasks";

CREATE POLICY tenant_scope ON "housekeeping_tasks" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=housekeeping_tasks.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=housekeeping_tasks.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "idempotency_records";

CREATE POLICY tenant_scope ON "idempotency_records" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=idempotency_records.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=idempotency_records.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "inventory_controls";

CREATE POLICY tenant_scope ON "inventory_controls" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=inventory_controls.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=inventory_controls.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "inventory_documents";

CREATE POLICY tenant_scope ON "inventory_documents" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=inventory_documents.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=inventory_documents.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "ledger_entries";

CREATE POLICY tenant_scope ON "ledger_entries" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=ledger_entries.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=ledger_entries.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "masters";

CREATE POLICY tenant_scope ON "masters" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=masters.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=masters.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "notification_settings";

CREATE POLICY tenant_scope ON "notification_settings" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=notification_settings.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=notification_settings.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "payments";

CREATE POLICY tenant_scope ON "payments" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=payments.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=payments.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "physical_rooms";

CREATE POLICY tenant_scope ON "physical_rooms" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=physical_rooms.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=physical_rooms.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "pos_invoice_items";

CREATE POLICY tenant_scope ON "pos_invoice_items" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pos_invoice_items.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pos_invoice_items.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "pos_invoices";

CREATE POLICY tenant_scope ON "pos_invoices" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pos_invoices.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pos_invoices.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "pos_payments";

CREATE POLICY tenant_scope ON "pos_payments" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pos_payments.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pos_payments.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "pos_refunds";

CREATE POLICY tenant_scope ON "pos_refunds" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pos_refunds.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pos_refunds.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "pricing_promotions";

CREATE POLICY tenant_scope ON "pricing_promotions" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pricing_promotions.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pricing_promotions.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "pricing_rules";

CREATE POLICY tenant_scope ON "pricing_rules" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pricing_rules.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pricing_rules.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "pricing_vouchers";

CREATE POLICY tenant_scope ON "pricing_vouchers" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pricing_vouchers.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=pricing_vouchers.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "refunds";

CREATE POLICY tenant_scope ON "refunds" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=refunds.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=refunds.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "reservation_guests";

CREATE POLICY tenant_scope ON "reservation_guests" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=reservation_guests.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=reservation_guests.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "reservation_nights";

CREATE POLICY tenant_scope ON "reservation_nights" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=reservation_nights.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=reservation_nights.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "reservation_rooms";

CREATE POLICY tenant_scope ON "reservation_rooms" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=reservation_rooms.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=reservation_rooms.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "reservations";

CREATE POLICY tenant_scope ON "reservations" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=reservations.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=reservations.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "room_blocks";

CREATE POLICY tenant_scope ON "room_blocks" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=room_blocks.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=room_blocks.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "room_type_availability";

CREATE POLICY tenant_scope ON "room_type_availability" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=room_type_availability.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=room_type_availability.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "room_types";

CREATE POLICY tenant_scope ON "room_types" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=room_types.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=room_types.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "service_stock_ingredients";

CREATE POLICY tenant_scope ON "service_stock_ingredients" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=service_stock_ingredients.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=service_stock_ingredients.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "service_stock_links";

CREATE POLICY tenant_scope ON "service_stock_links" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=service_stock_links.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=service_stock_links.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "stock_balances";

CREATE POLICY tenant_scope ON "stock_balances" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=stock_balances.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=stock_balances.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "stock_movements";

CREATE POLICY tenant_scope ON "stock_movements" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=stock_movements.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=stock_movements.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON "voucher_redemptions";

CREATE POLICY tenant_scope ON "voucher_redemptions" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=voucher_redemptions.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=voucher_redemptions.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

DROP POLICY tenant_scope ON tenant_users;

CREATE POLICY membership_read ON tenant_users FOR SELECT
        USING (tenant_id = nullif(current_setting('app.tenant_id', true),'') OR coalesce(current_setting('app.is_system', true),'') = 'true' OR coalesce(current_setting('app.is_service', true),'') = 'true');

CREATE POLICY membership_insert ON tenant_users FOR INSERT
        WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND EXISTS (
        SELECT 1 FROM users actor WHERE actor.id=nullif(current_setting('app.user_id',true),'')
        AND actor.active AND actor.global_role='USER') AND EXISTS (
        SELECT 1 FROM tenant_users owner WHERE owner.tenant_id=tenant_users.tenant_id
        AND owner.user_id=nullif(current_setting('app.user_id',true),'')
        AND owner.active AND owner.role='HOTEL_OWNER'))) OR (coalesce(current_setting('app.is_system', true),'') = 'true' AND role='HOTEL_OWNER' AND EXISTS (
        SELECT 1 FROM users target WHERE target.id=tenant_users.user_id
        AND target.active AND target.global_role='USER') AND NOT EXISTS (
        SELECT 1 FROM tenant_users existing WHERE existing.tenant_id=tenant_users.tenant_id)));

CREATE POLICY membership_update ON tenant_users FOR UPDATE
        USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND EXISTS (
        SELECT 1 FROM users actor WHERE actor.id=nullif(current_setting('app.user_id',true),'')
        AND actor.active AND actor.global_role='USER') AND EXISTS (
        SELECT 1 FROM tenant_users owner WHERE owner.tenant_id=tenant_users.tenant_id
        AND owner.user_id=nullif(current_setting('app.user_id',true),'')
        AND owner.active AND owner.role='HOTEL_OWNER')))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND EXISTS (
        SELECT 1 FROM users actor WHERE actor.id=nullif(current_setting('app.user_id',true),'')
        AND actor.active AND actor.global_role='USER') AND EXISTS (
        SELECT 1 FROM tenant_users owner WHERE owner.tenant_id=tenant_users.tenant_id
        AND owner.user_id=nullif(current_setting('app.user_id',true),'')
        AND owner.active AND owner.role='HOTEL_OWNER'))));

CREATE POLICY membership_delete ON tenant_users FOR DELETE USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND EXISTS (
        SELECT 1 FROM users actor WHERE actor.id=nullif(current_setting('app.user_id',true),'')
        AND actor.active AND actor.global_role='USER') AND EXISTS (
        SELECT 1 FROM tenant_users owner WHERE owner.tenant_id=tenant_users.tenant_id
        AND owner.user_id=nullif(current_setting('app.user_id',true),'')
        AND owner.active AND owner.role='HOTEL_OWNER'))));

DROP POLICY tenant_scope ON audit_logs;

CREATE POLICY tenant_scope ON audit_logs
        USING (((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=audit_logs.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))) OR (coalesce(current_setting('app.is_system', true),'') = 'true' AND (tenant_id IS NULL OR event IN ('tenant.created','tenant.updated','subscription.updated','system_user.created','system_user.updated','plan.created','plan.updated','plan.deleted','feature.updated','feature_override.upserted','feature_override.deleted','channex.property.created'))))) WITH CHECK (((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=audit_logs.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))) OR (coalesce(current_setting('app.is_system', true),'') = 'true' AND (tenant_id IS NULL OR event IN ('tenant.created','tenant.updated','subscription.updated','system_user.created','system_user.updated','plan.created','plan.updated','plan.deleted','feature.updated','feature_override.upserted','feature_override.deleted','channex.property.created')))));

DROP POLICY own_inbox ON notifications;

DROP POLICY own_read ON notifications;

DROP POLICY tenant_delivery ON notifications;

CREATE POLICY own_inbox ON notifications FOR SELECT USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=notifications.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))) AND
        recipient_user_id=nullif(current_setting('app.user_id',true),''))));

CREATE POLICY own_read ON notifications FOR UPDATE
        USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=notifications.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))) AND
        recipient_user_id=nullif(current_setting('app.user_id',true),'')))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=notifications.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))) AND
        recipient_user_id=nullif(current_setting('app.user_id',true),''))));

CREATE POLICY tenant_delivery ON notifications FOR INSERT
        WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=notifications.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

CREATE FUNCTION pms_room_quota_used(hotel_id text) RETURNS bigint
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog
        AS $$ DECLARE
            previous_service text := coalesce(current_setting('app.is_service',true),'false');
            used bigint;
        BEGIN
            IF NOT ((coalesce(current_setting('app.is_system', true),'') = 'true') AND EXISTS (SELECT 1 FROM public.users WHERE
        id=nullif(current_setting('app.user_id',true),'') AND active
        AND global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))) THEN
                RAISE EXCEPTION 'Quota access denied' USING ERRCODE='42501'; END IF;
            PERFORM set_config('app.is_service','true',true);
            SELECT count(*) INTO used FROM public.physical_rooms WHERE tenant_id=hotel_id AND active;
            PERFORM set_config('app.is_service',previous_service,true);
            RETURN used;
        EXCEPTION WHEN OTHERS THEN
            PERFORM set_config('app.is_service',previous_service,true);
            RAISE;
        END $$;

CREATE FUNCTION pms_provision_units(hotel_id text) RETURNS void
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog
        AS $$ DECLARE
            previous_service text := coalesce(current_setting('app.is_service',true),'false');
        BEGIN
            IF NOT ((coalesce(current_setting('app.is_system', true),'') = 'true') AND EXISTS (SELECT 1 FROM public.users WHERE
        id=nullif(current_setting('app.user_id',true),'') AND active
        AND global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))) THEN
                RAISE EXCEPTION 'Hotel provisioning denied' USING ERRCODE='42501'; END IF;
            PERFORM set_config('app.is_service','true',true);
            IF EXISTS (SELECT 1 FROM public.tenant_users WHERE tenant_id=hotel_id) THEN
                RAISE EXCEPTION 'Hotel provisioning denied' USING ERRCODE='42501'; END IF;
            INSERT INTO public.masters(id,tenant_id,catalog,name,data,active)
                SELECT gen_random_uuid()::text,hotel_id,'units',unit,'{}'::jsonb,true
                FROM unnest(ARRAY['Cái','Gói','Chai','Lon','Hộp','Bộ','Kg','Lít','Lần','Đêm']) unit
                ON CONFLICT (tenant_id,catalog,name) DO NOTHING;
            PERFORM set_config('app.is_service',previous_service,true);
        EXCEPTION WHEN OTHERS THEN
            PERFORM set_config('app.is_service',previous_service,true);
            RAISE;
        END $$;

UPDATE alembic_version SET version_num='0034_pms_tenant_authorization' WHERE alembic_version.version_num = '0033_merge_room_history';

-- Running upgrade 0034_pms_tenant_authorization -> 0035_owner_saas_billing

CREATE POLICY owner_read ON saas_invoices FOR SELECT USING (
            tenant_id = nullif(current_setting('app.tenant_id', true),'') AND EXISTS (
                SELECT 1 FROM tenant_users membership
                JOIN users actor ON actor.id = membership.user_id
                WHERE membership.tenant_id = saas_invoices.tenant_id
                  AND membership.user_id = nullif(current_setting('app.user_id', true), '')
                  AND membership.role = 'HOTEL_OWNER' AND membership.active AND actor.active
            )
        );

CREATE POLICY owner_read ON saas_payments FOR SELECT USING (
            tenant_id = nullif(current_setting('app.tenant_id', true),'') AND EXISTS (
                SELECT 1 FROM tenant_users membership
                JOIN users actor ON actor.id = membership.user_id
                WHERE membership.tenant_id = saas_payments.tenant_id
                  AND membership.user_id = nullif(current_setting('app.user_id', true), '')
                  AND membership.role = 'HOTEL_OWNER' AND membership.active AND actor.active
            )
        );

UPDATE alembic_version SET version_num='0035_owner_saas_billing' WHERE alembic_version.version_num = '0034_pms_tenant_authorization';

-- Running upgrade 0035_owner_saas_billing -> 0036_channel_support

CREATE POLICY channel_support ON "channel_booking_reviews" USING ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER')))) WITH CHECK ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))));

CREATE POLICY channel_support ON "channel_bookings" USING ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER')))) WITH CHECK ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))));

CREATE POLICY channel_support ON "channel_connections" USING ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER')))) WITH CHECK ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))));

CREATE POLICY channel_support ON "channel_jobs" USING ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER')))) WITH CHECK ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))));

CREATE POLICY channel_support ON "channel_mappings" USING ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER')))) WITH CHECK ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))));

CREATE POLICY channel_support ON "channel_revisions" USING ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER')))) WITH CHECK ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))));

CREATE POLICY channel_support ON "room_types" FOR SELECT USING ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))));

CREATE POLICY channel_support ON "physical_rooms" FOR SELECT USING ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))));

CREATE POLICY channel_support ON audit_logs USING (((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))) AND (event LIKE 'channel.%' OR event LIKE 'channex.%'))) WITH CHECK (((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))) AND (event LIKE 'channel.%' OR event LIKE 'channex.%')));

UPDATE alembic_version SET version_num='0036_channel_support' WHERE alembic_version.version_num = '0035_owner_saas_billing';

-- Running upgrade 0036_channel_support -> 0037_channel_rate_safety

ALTER TABLE channel_mappings ADD COLUMN inbound_rate_plan_ids JSONB DEFAULT '[]' NOT NULL;

ALTER TABLE channel_revisions ADD COLUMN money_snapshot JSONB DEFAULT '{}' NOT NULL;

ALTER TABLE commission_settlements ALTER COLUMN percent DROP NOT NULL;

UPDATE alembic_version SET version_num='0037_channel_rate_safety' WHERE alembic_version.version_num = '0036_channel_support';

-- Running upgrade 0037_channel_rate_safety -> 0038_commission_review

CREATE TABLE commission_reviews (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    commission_id VARCHAR(40) NOT NULL,
    room_net NUMERIC(19, 4) NOT NULL,
    base_room_net NUMERIC(19, 4) NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    base_amount NUMERIC(19, 4) NOT NULL,
    base_currency VARCHAR(3) NOT NULL,
    exchange_rate NUMERIC(19, 8) NOT NULL,
    evidence JSONB NOT NULL,
    allocations JSONB NOT NULL,
    reason VARCHAR(1000) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_commission_reviews PRIMARY KEY (id),
    CONSTRAINT uq_commission_reviews_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_commission_reviews_tenant_id_commission_id_commissio_1cf0 FOREIGN KEY(tenant_id, commission_id) REFERENCES commission_settlements (tenant_id, id),
    CONSTRAINT ck_commission_reviews_valid_amounts CHECK (room_net >= 0 AND base_room_net >= 0 AND amount >= 0 AND base_amount >= 0 AND amount <= room_net),
    CONSTRAINT ck_commission_reviews_review_details CHECK (exchange_rate > 0 AND length(btrim(reason)) > 0),
    CONSTRAINT fk_commission_reviews_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_commission_reviews_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_commission_reviews_latest ON commission_reviews (tenant_id, commission_id, created_at, id);

CREATE TABLE commission_recoveries (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    commission_id VARCHAR(40) NOT NULL,
    cash_document_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_commission_recoveries PRIMARY KEY (id),
    CONSTRAINT uq_commission_recoveries_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT uq_commission_recoveries_tenant_id_cash_document_id UNIQUE (tenant_id, cash_document_id),
    CONSTRAINT fk_commission_recoveries_tenant_id_commission_id_commis_2695 FOREIGN KEY(tenant_id, commission_id) REFERENCES commission_settlements (tenant_id, id),
    CONSTRAINT fk_commission_recoveries_tenant_id_cash_document_id_cas_994a FOREIGN KEY(tenant_id, cash_document_id) REFERENCES cash_documents (tenant_id, id),
    CONSTRAINT fk_commission_recoveries_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "commission_reviews" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "commission_reviews" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "commission_reviews" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=commission_reviews.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=commission_reviews.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "commission_reviews" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

ALTER TABLE "commission_recoveries" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "commission_recoveries" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "commission_recoveries" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=commission_recoveries.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=commission_recoveries.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "commission_recoveries" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

UPDATE alembic_version SET version_num='0038_commission_review' WHERE alembic_version.version_num = '0037_channel_rate_safety';

-- Running upgrade 0038_commission_review -> 0039_saas_recovery

ALTER TABLE saas_payments ADD CONSTRAINT uq_saas_payments_tenant_id_id UNIQUE (tenant_id, id);

CREATE TABLE saas_refunds (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    invoice_id VARCHAR(40) NOT NULL,
    payment_id VARCHAR(40) NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    reason VARCHAR(1000) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_saas_refunds PRIMARY KEY (id),
    CONSTRAINT fk_saas_refunds_tenant_id_invoice_id_saas_invoices FOREIGN KEY(tenant_id, invoice_id) REFERENCES saas_invoices (tenant_id, id),
    CONSTRAINT fk_saas_refunds_tenant_id_payment_id_saas_payments FOREIGN KEY(tenant_id, payment_id) REFERENCES saas_payments (tenant_id, id),
    CONSTRAINT ck_saas_refunds_positive_amount CHECK (amount > 0 AND amount <= 999999999999999.9999),
    CONSTRAINT ck_saas_refunds_reason CHECK (length(trim(reason)) > 0),
    CONSTRAINT fk_saas_refunds_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_saas_refunds_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_saas_refunds_invoice ON saas_refunds (tenant_id, invoice_id, created_at);

CREATE INDEX ix_saas_refunds_payment ON saas_refunds (tenant_id, payment_id);

CREATE TABLE saas_operational_access (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    subscription_id VARCHAR(40) NOT NULL,
    plan_id VARCHAR(40) NOT NULL,
    subscription_end TIMESTAMP WITH TIME ZONE,
    until TIMESTAMP WITH TIME ZONE,
    reason VARCHAR(1000) NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_saas_operational_access PRIMARY KEY (id),
    CONSTRAINT ck_saas_operational_access_reason CHECK (length(trim(reason)) > 0),
    CONSTRAINT ck_saas_operational_access_bounded_access CHECK (until IS NULL OR (until > created_at AND until <= created_at + interval '7 days')),
    CONSTRAINT fk_saas_operational_access_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_saas_operational_access_subscription_id_subscriptions FOREIGN KEY(subscription_id) REFERENCES subscriptions (id),
    CONSTRAINT fk_saas_operational_access_plan_id_plans FOREIGN KEY(plan_id) REFERENCES plans (id),
    CONSTRAINT fk_saas_operational_access_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_saas_operational_access_latest ON saas_operational_access (tenant_id, created_at, id);

ALTER TABLE saas_refunds ENABLE ROW LEVEL SECURITY;

ALTER TABLE saas_refunds FORCE ROW LEVEL SECURITY;

CREATE POLICY system_scope ON saas_refunds USING (coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "saas_refunds" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

ALTER TABLE saas_operational_access ENABLE ROW LEVEL SECURITY;

ALTER TABLE saas_operational_access FORCE ROW LEVEL SECURITY;

CREATE POLICY system_scope ON saas_operational_access USING (coalesce(current_setting('app.is_system', true),'') = 'true') WITH CHECK (coalesce(current_setting('app.is_system', true),'') = 'true');

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "saas_operational_access" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

CREATE POLICY owner_read ON saas_refunds FOR SELECT USING (
        tenant_id = nullif(current_setting('app.tenant_id', true),'') AND EXISTS (SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=saas_refunds.tenant_id AND m.user_id=nullif(current_setting('app.user_id',true),'')
            AND m.role='HOTEL_OWNER' AND m.active AND u.active));

CREATE POLICY tenant_read ON saas_operational_access FOR SELECT USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=saas_operational_access.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

CREATE FUNCTION pms_saas_refund_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE original numeric; already_refunded numeric;
        BEGIN
            PERFORM 1 FROM saas_invoices WHERE tenant_id=NEW.tenant_id AND id=NEW.invoice_id
                AND voided_at IS NULL FOR UPDATE;
            IF NOT FOUND THEN RAISE EXCEPTION 'Invoice is unavailable' USING ERRCODE='23514'; END IF;
            SELECT amount INTO original FROM saas_payments WHERE tenant_id=NEW.tenant_id
                AND invoice_id=NEW.invoice_id AND id=NEW.payment_id;
            IF NOT FOUND THEN RAISE EXCEPTION 'Payment does not belong to invoice' USING ERRCODE='23514'; END IF;
            SELECT coalesce(sum(amount),0) INTO already_refunded FROM saas_refunds
                WHERE tenant_id=NEW.tenant_id AND payment_id=NEW.payment_id;
            IF NEW.amount + already_refunded > original THEN
                RAISE EXCEPTION 'Refund exceeds payment' USING ERRCODE='23514'; END IF;
            RETURN NEW;
        END $$;

CREATE TRIGGER saas_refund_balance BEFORE INSERT ON saas_refunds FOR EACH ROW EXECUTE FUNCTION pms_saas_refund_guard();

CREATE OR REPLACE FUNCTION pms_saas_payment_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE invoice_total numeric; voided timestamptz; paid numeric; refunded numeric;
        BEGIN
            SELECT amount,voided_at INTO invoice_total,voided FROM saas_invoices
                WHERE tenant_id=NEW.tenant_id AND id=NEW.invoice_id FOR UPDATE;
            IF NOT FOUND OR voided IS NOT NULL THEN
                RAISE EXCEPTION 'Invoice is unavailable or void' USING ERRCODE='23514'; END IF;
            SELECT coalesce(sum(amount),0) INTO paid FROM saas_payments WHERE tenant_id=NEW.tenant_id AND invoice_id=NEW.invoice_id;
            SELECT coalesce(sum(amount),0) INTO refunded FROM saas_refunds WHERE tenant_id=NEW.tenant_id AND invoice_id=NEW.invoice_id;
            IF paid - refunded + NEW.amount > invoice_total THEN
                RAISE EXCEPTION 'Payment exceeds invoice balance' USING ERRCODE='23514'; END IF;
            RETURN NEW;
        END $$;

CREATE OR REPLACE FUNCTION pms_saas_invoice_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE paid numeric; refunded numeric;
        BEGIN
            IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Invoice history is immutable' USING ERRCODE='42501'; END IF;
            IF ROW(NEW.id,NEW.number,NEW.tenant_id,NEW.description,NEW.amount,NEW.currency,NEW.due_date,NEW.user_id,NEW.created_at)
                IS DISTINCT FROM ROW(OLD.id,OLD.number,OLD.tenant_id,OLD.description,OLD.amount,OLD.currency,OLD.due_date,OLD.user_id,OLD.created_at)
                OR OLD.voided_at IS NOT NULL OR NEW.voided_at IS NULL THEN
                RAISE EXCEPTION 'Invoice history is immutable' USING ERRCODE='42501'; END IF;
            SELECT coalesce(sum(amount),0) INTO paid FROM saas_payments WHERE tenant_id=OLD.tenant_id AND invoice_id=OLD.id;
            SELECT coalesce(sum(amount),0) INTO refunded FROM saas_refunds WHERE tenant_id=OLD.tenant_id AND invoice_id=OLD.id;
            IF paid-refunded <> 0 THEN RAISE EXCEPTION 'Paid invoice cannot be voided' USING ERRCODE='23514'; END IF;
            RETURN NEW;
        END $$;

CREATE FUNCTION pms_saas_access_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
        PERFORM 1 FROM subscriptions WHERE id=NEW.subscription_id AND tenant_id=NEW.tenant_id
            AND plan_id=NEW.plan_id AND end_date IS NOT DISTINCT FROM NEW.subscription_end;
        IF NOT FOUND THEN RAISE EXCEPTION 'Subscription does not belong to hotel' USING ERRCODE='23514'; END IF;
        RETURN NEW; END $$;

CREATE TRIGGER saas_access_tenant BEFORE INSERT ON saas_operational_access FOR EACH ROW EXECUTE FUNCTION pms_saas_access_guard();

UPDATE alembic_version SET version_num='0039_saas_recovery' WHERE alembic_version.version_num = '0038_commission_review';

-- Running upgrade 0039_saas_recovery -> 0040_channel_exceptions

CREATE TABLE channel_sync_incidents (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    event_code VARCHAR(20) NOT NULL,
    channel_id VARCHAR(36),
    channel_event_id VARCHAR(36),
    channel_name VARCHAR(160) NOT NULL,
    error_type VARCHAR(160) NOT NULL,
    details JSONB NOT NULL,
    assignee_id VARCHAR(40),
    resolved_at TIMESTAMP WITH TIME ZONE,
    resolved_by VARCHAR(40),
    resolution_note VARCHAR(1000) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_channel_sync_incidents PRIMARY KEY (id),
    CONSTRAINT uq_channel_sync_incidents_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT uq_channel_sync_incidents_tenant_id_fingerprint UNIQUE (tenant_id, fingerprint),
    CONSTRAINT ck_channel_sync_incidents_event CHECK (event_code IN ('sync_error','sync_warning','rate_error')),
    CONSTRAINT fk_channel_sync_incidents_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_channel_sync_incidents_assignee_id_users FOREIGN KEY(assignee_id) REFERENCES users (id),
    CONSTRAINT fk_channel_sync_incidents_resolved_by_users FOREIGN KEY(resolved_by) REFERENCES users (id)
);

CREATE INDEX ix_channel_sync_incidents_pending ON channel_sync_incidents (tenant_id, resolved_at, created_at);

CREATE TABLE channel_review_resolutions (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    review_id VARCHAR(40) NOT NULL,
    reservation_id VARCHAR(40) NOT NULL,
    actor_id VARCHAR(40) NOT NULL,
    reason VARCHAR(1000) NOT NULL,
    snapshot JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_channel_review_resolutions PRIMARY KEY (id),
    CONSTRAINT uq_channel_review_resolutions_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT uq_channel_review_resolutions_tenant_id_review_id UNIQUE (tenant_id, review_id),
    CONSTRAINT fk_channel_review_resolutions_tenant_id_review_id_chann_5a89 FOREIGN KEY(tenant_id, review_id) REFERENCES channel_booking_reviews (tenant_id, id),
    CONSTRAINT fk_channel_review_resolutions_tenant_id_reservation_id__3819 FOREIGN KEY(tenant_id, reservation_id) REFERENCES reservations (tenant_id, id),
    CONSTRAINT ck_channel_review_resolutions_reason CHECK (length(btrim(reason)) > 0),
    CONSTRAINT fk_channel_review_resolutions_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_channel_review_resolutions_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id)
);

CREATE TABLE channel_action_receipts (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    key VARCHAR(128) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    response JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_channel_action_receipts PRIMARY KEY (id),
    CONSTRAINT uq_channel_action_receipts_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT uq_channel_action_receipts_tenant_id_key UNIQUE (tenant_id, key),
    CONSTRAINT fk_channel_action_receipts_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "channel_sync_incidents" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "channel_sync_incidents" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "channel_sync_incidents" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_sync_incidents.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_sync_incidents.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

ALTER TABLE "channel_review_resolutions" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "channel_review_resolutions" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "channel_review_resolutions" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_review_resolutions.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_review_resolutions.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

ALTER TABLE "channel_action_receipts" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "channel_action_receipts" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "channel_action_receipts" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_action_receipts.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=channel_action_receipts.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

CREATE POLICY channel_support ON channel_sync_incidents USING ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER')))) WITH CHECK ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))));

CREATE POLICY channel_support ON channel_action_receipts USING ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER')))) WITH CHECK ((tenant_id=nullif(current_setting('app.tenant_id',true),'')
    AND coalesce(current_setting('app.channel_support',true),'')='true'
    AND EXISTS (SELECT 1 FROM users actor
        WHERE actor.id=nullif(current_setting('app.user_id',true),'') AND actor.active
        AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))));

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "channel_review_resolutions" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "channel_action_receipts" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

UPDATE alembic_version SET version_num='0040_channel_exceptions' WHERE alembic_version.version_num = '0039_saas_recovery';

-- Running upgrade 0040_channel_exceptions -> 0041_operational_days

CREATE TABLE night_audits (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    business_date DATE NOT NULL,
    timezone VARCHAR(80) NOT NULL,
    actor_id VARCHAR(40) NOT NULL,
    actor_name VARCHAR(160) NOT NULL,
    reason VARCHAR(1000) NOT NULL,
    snapshot JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_night_audits PRIMARY KEY (id),
    CONSTRAINT uq_night_audits_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT uq_night_audits_tenant_id_business_date UNIQUE (tenant_id, business_date),
    CONSTRAINT fk_night_audits_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id),
    CONSTRAINT fk_night_audits_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id)
);

CREATE TABLE revenue_recognitions (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    audit_id VARCHAR(40) NOT NULL,
    business_date DATE NOT NULL,
    source_kind VARCHAR(16) NOT NULL,
    source_id VARCHAR(40) NOT NULL,
    source_date DATE NOT NULL,
    amount NUMERIC(19, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    base_amount NUMERIC(19, 4) NOT NULL,
    base_currency VARCHAR(3) NOT NULL,
    details JSONB NOT NULL,
    CONSTRAINT pk_revenue_recognitions PRIMARY KEY (id),
    CONSTRAINT uq_revenue_recognitions_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT uq_revenue_recognitions_tenant_id_audit_id_source_kind__2322 UNIQUE (tenant_id, audit_id, source_kind, source_id),
    CONSTRAINT fk_revenue_recognitions_tenant_id_audit_id_night_audits FOREIGN KEY(tenant_id, audit_id) REFERENCES night_audits (tenant_id, id),
    CONSTRAINT fk_revenue_recognitions_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "night_audits" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "night_audits" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "night_audits" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=night_audits.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=night_audits.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "night_audits" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

ALTER TABLE "revenue_recognitions" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "revenue_recognitions" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "revenue_recognitions" USING ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=revenue_recognitions.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active))))) WITH CHECK ((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=revenue_recognitions.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))));

CREATE OR REPLACE FUNCTION pms_reject_mutation() RETURNS trigger
      LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Append-only record' USING ERRCODE='42501'; END $$;

CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "revenue_recognitions" FOR EACH ROW EXECUTE FUNCTION pms_reject_mutation();

CREATE INDEX ix_revenue_recognitions_day ON revenue_recognitions (tenant_id, business_date, currency);

CREATE FUNCTION pms_guard_closed_day() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE hotel text; closed date; target date; zone text;
    BEGIN
      hotel := CASE WHEN TG_OP='DELETE' THEN OLD.tenant_id ELSE NEW.tenant_id END;
      SELECT coalesce(settings->>'timezone','Asia/Ho_Chi_Minh') INTO zone FROM tenants WHERE id=hotel FOR UPDATE;
      SELECT max(business_date) INTO closed FROM night_audits WHERE tenant_id=hotel;
      IF closed IS NOT NULL THEN
        IF TG_TABLE_NAME='reservation_nights' THEN
          IF TG_OP <> 'INSERT' AND OLD.date <= closed THEN
            RAISE EXCEPTION 'Closed hotel day cannot be rewritten' USING ERRCODE='23514';
          END IF;
          IF TG_OP <> 'DELETE' AND NEW.date <= closed THEN
            RAISE EXCEPTION 'Closed hotel day cannot be rewritten' USING ERRCODE='23514';
          END IF;
        ELSE
          IF TG_TABLE_NAME='ledger_entries' THEN
            target := coalesce(NEW.booked_at,(NEW.created_at AT TIME ZONE zone)::date);
          ELSE
            target := (NEW.created_at AT TIME ZONE zone)::date;
          END IF;
          IF target <= closed THEN
            RAISE EXCEPTION 'Closed hotel day cannot receive backdated money' USING ERRCODE='23514';
          END IF;
        END IF;
      END IF;
      IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
    END $$;

CREATE TRIGGER closed_day_guard BEFORE INSERT OR UPDATE OR DELETE ON reservation_nights FOR EACH ROW EXECUTE FUNCTION pms_guard_closed_day();

CREATE TRIGGER closed_day_guard BEFORE INSERT ON "ledger_entries" FOR EACH ROW EXECUTE FUNCTION pms_guard_closed_day();

CREATE TRIGGER closed_day_guard BEFORE INSERT ON "charges" FOR EACH ROW EXECUTE FUNCTION pms_guard_closed_day();

CREATE TRIGGER closed_day_guard BEFORE INSERT ON "payments" FOR EACH ROW EXECUTE FUNCTION pms_guard_closed_day();

CREATE TRIGGER closed_day_guard BEFORE INSERT ON "refunds" FOR EACH ROW EXECUTE FUNCTION pms_guard_closed_day();

UPDATE alembic_version SET version_num='0041_operational_days' WHERE alembic_version.version_num = '0040_channel_exceptions';

-- Running upgrade 0041_operational_days -> 0042_hotel_currencies

ALTER TABLE reservations DROP CONSTRAINT ck_reservations_fx_snapshot;

ALTER TABLE reservations ADD CONSTRAINT ck_reservations_fx_snapshot CHECK (base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND exchange_rate > 0);

ALTER TABLE reservation_nights DROP CONSTRAINT ck_reservation_nights_fx_snapshot;

ALTER TABLE reservation_nights ADD CONSTRAINT ck_reservation_nights_fx_snapshot CHECK (base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND exchange_rate > 0);

ALTER TABLE charges DROP CONSTRAINT ck_charges_fx_snapshot;

ALTER TABLE charges ADD CONSTRAINT ck_charges_fx_snapshot CHECK (base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND exchange_rate > 0);

ALTER TABLE payments DROP CONSTRAINT ck_payments_fx_snapshot;

ALTER TABLE payments ADD CONSTRAINT ck_payments_fx_snapshot CHECK (base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND exchange_rate > 0);

ALTER TABLE refunds DROP CONSTRAINT ck_refunds_fx_snapshot;

ALTER TABLE refunds ADD CONSTRAINT ck_refunds_fx_snapshot CHECK (base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND exchange_rate > 0);

ALTER TABLE ledger_entries DROP CONSTRAINT ck_ledger_entries_fx_snapshot;

ALTER TABLE ledger_entries ADD CONSTRAINT ck_ledger_entries_fx_snapshot CHECK (base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND exchange_rate > 0);

ALTER TABLE pos_invoices DROP CONSTRAINT ck_pos_invoices_fx_snapshot;

ALTER TABLE pos_invoices ADD CONSTRAINT ck_pos_invoices_fx_snapshot CHECK (base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND exchange_rate > 0);

ALTER TABLE pos_invoice_items DROP CONSTRAINT ck_pos_invoice_items_fx_snapshot;

ALTER TABLE pos_invoice_items ADD CONSTRAINT ck_pos_invoice_items_fx_snapshot CHECK (base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND exchange_rate > 0);

ALTER TABLE pos_payments DROP CONSTRAINT ck_pos_payments_fx_snapshot;

ALTER TABLE pos_payments ADD CONSTRAINT ck_pos_payments_fx_snapshot CHECK (base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND exchange_rate > 0);

ALTER TABLE pos_refunds DROP CONSTRAINT ck_pos_refunds_fx_snapshot;

ALTER TABLE pos_refunds ADD CONSTRAINT ck_pos_refunds_fx_snapshot CHECK (base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND exchange_rate > 0);

ALTER TABLE cash_documents DROP CONSTRAINT ck_cash_documents_fx_snapshot;

ALTER TABLE cash_documents ADD CONSTRAINT ck_cash_documents_fx_snapshot CHECK (base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND exchange_rate > 0);

ALTER TABLE exchange_rates DROP CONSTRAINT ck_exchange_rates_currencies;

ALTER TABLE exchange_rates ADD CONSTRAINT ck_exchange_rates_currencies CHECK (currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD'));

ALTER TABLE commission_settlements DROP CONSTRAINT ck_commission_settlements_currency_snapshot;

ALTER TABLE commission_settlements ADD CONSTRAINT ck_commission_settlements_currency_snapshot CHECK (currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND base_currency IN ('VND','USD','EUR','GBP','JPY','KRW','CNY','HKD','SGD','THB','AUD','CAD','CHF','NZD','MYR','IDR','PHP','INR','AED','TWD') AND exchange_rate > 0);

UPDATE alembic_version SET version_num='0042_hotel_currencies' WHERE alembic_version.version_num = '0041_operational_days';

-- Running upgrade 0042_hotel_currencies -> 0043_plan_room_pricing

ALTER TABLE plans ADD COLUMN pricing_rules JSONB DEFAULT CAST('{"baseRooms":15,"extraRoomPrice":"0","extraRoomPriceYear":"0","adjustments":[{"aboveRooms":30,"percent":"0"},{"aboveRooms":50,"percent":"0"},{"aboveRooms":100,"percent":"0"}]}' AS JSONB) NOT NULL;

UPDATE alembic_version SET version_num='0043_plan_room_pricing' WHERE alembic_version.version_num = '0042_hotel_currencies';

-- Running upgrade 0043_plan_room_pricing -> 0044_audit_ip

ALTER TABLE audit_logs ADD COLUMN ip_address VARCHAR(45);

ALTER TABLE audit_logs ADD COLUMN ip_source VARCHAR(20);

UPDATE alembic_version SET version_num='0044_audit_ip' WHERE alembic_version.version_num = '0043_plan_room_pricing';

-- Running upgrade 0044_audit_ip -> 0045_room_type_details

ALTER TABLE room_types ADD COLUMN floor VARCHAR(120);

ALTER TABLE room_types ADD COLUMN bed_type_id VARCHAR(40);

ALTER TABLE room_types ADD CONSTRAINT ck_room_types_valid_floor CHECK (floor IS NULL OR (floor = btrim(floor) AND length(floor) > 0));

ALTER TABLE room_types ADD CONSTRAINT fk_room_types_tenant_id_bed_type_id_masters FOREIGN KEY(tenant_id, bed_type_id) REFERENCES masters (tenant_id, id);

UPDATE alembic_version SET version_num='0045_room_type_details' WHERE alembic_version.version_num = '0044_audit_ip';

-- Running upgrade 0045_room_type_details -> 0046_channel_workflow

ALTER TABLE channel_connections ADD COLUMN onboarding_state JSONB DEFAULT '{}'::jsonb NOT NULL;

ALTER TABLE channel_connections ADD COLUMN booking_hotel_id VARCHAR(120);

ALTER TABLE channel_connections ADD CONSTRAINT uq_channel_connections_environment_booking_hotel_id UNIQUE (environment, booking_hotel_id);

UPDATE alembic_version SET version_num='0046_channel_workflow' WHERE alembic_version.version_num = '0045_room_type_details';

-- Running upgrade 0046_channel_workflow -> 0047_room_rate_plans

CREATE TABLE room_rate_plans (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    room_type_id VARCHAR(40) NOT NULL,
    name VARCHAR(120) NOT NULL,
    channel VARCHAR(40) NOT NULL,
    base_price NUMERIC(19, 4) NOT NULL,
    active BOOLEAN NOT NULL,
    remote_rate_plan_id VARCHAR(36),
    environment VARCHAR(12),
    property_id VARCHAR(36),
    CONSTRAINT pk_room_rate_plans PRIMARY KEY (id),
    CONSTRAINT uq_room_rate_plans_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT uq_room_rate_plans_tenant_id_room_type_id_name UNIQUE (tenant_id, room_type_id, name),
    CONSTRAINT uq_room_rate_plans_tenant_id_environment_property_id_re_4dee UNIQUE (tenant_id, environment, property_id, remote_rate_plan_id),
    CONSTRAINT fk_room_rate_plans_tenant_id_room_type_id_room_types FOREIGN KEY(tenant_id, room_type_id) REFERENCES room_types (tenant_id, id),
    CONSTRAINT ck_room_rate_plans_positive_price CHECK (base_price > 0),
    CONSTRAINT fk_room_rate_plans_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE TABLE daily_plan_rates (
    id VARCHAR(40) NOT NULL,
    tenant_id VARCHAR(40) NOT NULL,
    rate_plan_id VARCHAR(40) NOT NULL,
    date DATE NOT NULL,
    price NUMERIC(19, 4) NOT NULL,
    stop_sell BOOLEAN NOT NULL,
    CONSTRAINT pk_daily_plan_rates PRIMARY KEY (id),
    CONSTRAINT uq_daily_plan_rates_tenant_id_rate_plan_id_date UNIQUE (tenant_id, rate_plan_id, date),
    CONSTRAINT fk_daily_plan_rates_tenant_id_rate_plan_id_room_rate_plans FOREIGN KEY(tenant_id, rate_plan_id) REFERENCES room_rate_plans (tenant_id, id),
    CONSTRAINT ck_daily_plan_rates_positive_price CHECK (price > 0),
    CONSTRAINT fk_daily_plan_rates_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

ALTER TABLE "room_rate_plans" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "room_rate_plans" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "room_rate_plans" USING (((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=room_rate_plans.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))) OR (tenant_id=nullif(current_setting('app.tenant_id',true),'')
            AND coalesce(current_setting('app.channel_support',true),'')='true'
            AND EXISTS (SELECT 1 FROM users actor WHERE actor.id=nullif(current_setting('app.user_id',true),'')
                AND actor.active AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))))) WITH CHECK (((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=room_rate_plans.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))) OR (tenant_id=nullif(current_setting('app.tenant_id',true),'')
            AND coalesce(current_setting('app.channel_support',true),'')='true'
            AND EXISTS (SELECT 1 FROM users actor WHERE actor.id=nullif(current_setting('app.user_id',true),'')
                AND actor.active AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER')))));

ALTER TABLE "daily_plan_rates" ENABLE ROW LEVEL SECURITY;

ALTER TABLE "daily_plan_rates" FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_scope ON "daily_plan_rates" USING (((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=daily_plan_rates.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))) OR (tenant_id=nullif(current_setting('app.tenant_id',true),'')
            AND coalesce(current_setting('app.channel_support',true),'')='true'
            AND EXISTS (SELECT 1 FROM users actor WHERE actor.id=nullif(current_setting('app.user_id',true),'')
                AND actor.active AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))))) WITH CHECK (((coalesce(current_setting('app.is_service', true),'') = 'true' OR (tenant_id = nullif(current_setting('app.tenant_id', true),'') AND (
        nullif(current_setting('app.user_id', true),'') IS NULL OR EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=daily_plan_rates.tenant_id
            AND m.user_id=nullif(current_setting('app.user_id', true),'')
            AND m.active AND u.active)))) OR (tenant_id=nullif(current_setting('app.tenant_id',true),'')
            AND coalesce(current_setting('app.channel_support',true),'')='true'
            AND EXISTS (SELECT 1 FROM users actor WHERE actor.id=nullif(current_setting('app.user_id',true),'')
                AND actor.active AND actor.global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER')))));

UPDATE alembic_version SET version_num='0047_room_rate_plans' WHERE alembic_version.version_num = '0046_channel_workflow';

-- Running upgrade 0047_room_rate_plans -> 0048_ai_marketing_feature

ALTER TABLE feature_controls DROP CONSTRAINT ck_feature_controls_known_code;

ALTER TABLE feature_controls ADD CONSTRAINT ck_feature_controls_known_code CHECK (code IN ('DASHBOARD','ROOM_DIAGRAM','RESERVATION_VIEW','RESERVATION_CREATE','TAPE_CHART','ARI_MANAGEMENT','HOUSEKEEPING','POS_SALES','CASHBOOK','REPORTS_BASIC','OTA_SYNC','REPORTS_ADVANCED','INVENTORY_WAREHOUSE','MULTI_CURRENCY','VOUCHER_PROMO','API_EXTERNAL','AI_MARKETING_PAGES'));

ALTER TABLE tenant_feature_overrides DROP CONSTRAINT ck_tenant_feature_overrides_known_code;

ALTER TABLE tenant_feature_overrides ADD CONSTRAINT ck_tenant_feature_overrides_known_code CHECK (code IN ('DASHBOARD','ROOM_DIAGRAM','RESERVATION_VIEW','RESERVATION_CREATE','TAPE_CHART','ARI_MANAGEMENT','HOUSEKEEPING','POS_SALES','CASHBOOK','REPORTS_BASIC','OTA_SYNC','REPORTS_ADVANCED','INVENTORY_WAREHOUSE','MULTI_CURRENCY','VOUCHER_PROMO','API_EXTERNAL','AI_MARKETING_PAGES'));

UPDATE alembic_version SET version_num='0048_ai_marketing_feature' WHERE alembic_version.version_num = '0047_room_rate_plans';

-- Running upgrade 0048_ai_marketing_feature -> 0049_ai_provider_settings

CREATE TABLE ai_provider_settings (
    id VARCHAR(20) NOT NULL,
    enabled BOOLEAN NOT NULL,
    model VARCHAR(120) NOT NULL,
    daily_limit INTEGER NOT NULL,
    key_ciphertext TEXT,
    version INTEGER NOT NULL,
    CONSTRAINT pk_ai_provider_settings PRIMARY KEY (id),
    CONSTRAINT ck_ai_provider_settings_singleton CHECK (id = 'chatbot'),
    CONSTRAINT ck_ai_provider_settings_daily_limit CHECK (daily_limit BETWEEN 1 AND 1000),
    CONSTRAINT ck_ai_provider_settings_version CHECK (version > 0)
);

ALTER TABLE ai_provider_settings ENABLE ROW LEVEL SECURITY;

ALTER TABLE ai_provider_settings FORCE ROW LEVEL SECURITY;

CREATE POLICY ai_settings_read ON ai_provider_settings FOR SELECT USING (coalesce(current_setting('app.user_id', true),'') <> '');

CREATE POLICY ai_settings_insert ON ai_provider_settings FOR INSERT WITH CHECK (current_setting('app.is_system', true)='true' AND EXISTS (SELECT 1 FROM users WHERE id=current_setting('app.user_id', true) AND global_role='SUPER_ADMIN' AND active));

CREATE POLICY ai_settings_update ON ai_provider_settings FOR UPDATE USING (current_setting('app.is_system', true)='true' AND EXISTS (SELECT 1 FROM users WHERE id=current_setting('app.user_id', true) AND global_role='SUPER_ADMIN' AND active)) WITH CHECK (current_setting('app.is_system', true)='true' AND EXISTS (SELECT 1 FROM users WHERE id=current_setting('app.user_id', true) AND global_role='SUPER_ADMIN' AND active));

UPDATE alembic_version SET version_num='0049_ai_provider_settings' WHERE alembic_version.version_num = '0048_ai_marketing_feature';

-- Running upgrade 0049_ai_provider_settings -> 0050_metrics_marketing_ai

ALTER TABLE ai_provider_settings DROP CONSTRAINT ck_ai_provider_settings_singleton;

ALTER TABLE ai_provider_settings ADD CONSTRAINT ck_ai_provider_settings_singleton CHECK (id IN ('chatbot','marketing'));

CREATE TABLE metric_measurements (
    id VARCHAR(40) NOT NULL,
    run_id VARCHAR(80) NOT NULL,
    metric_code VARCHAR(8) NOT NULL,
    environment VARCHAR(80) NOT NULL,
    status VARCHAR(20) NOT NULL,
    measured_at TIMESTAMP WITH TIME ZONE NOT NULL,
    value NUMERIC(19, 6),
    unit VARCHAR(16) NOT NULL,
    total INTEGER NOT NULL,
    passed INTEGER NOT NULL,
    failed INTEGER NOT NULL,
    skipped INTEGER NOT NULL,
    evidence JSONB NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    recorded_by VARCHAR(40) NOT NULL,
    CONSTRAINT pk_metric_measurements PRIMARY KEY (id),
    CONSTRAINT uq_metric_measurement_run_code UNIQUE (run_id, metric_code),
    CONSTRAINT ck_metric_measurements_status CHECK (status IN ('passed','failed','partial','not_verified')),
    CONSTRAINT ck_metric_measurements_counts CHECK (total >= 0 AND passed >= 0 AND failed >= 0 AND skipped >= 0 AND passed + failed + skipped <= total),
    CONSTRAINT ck_metric_measurements_value CHECK (value IS NULL OR value >= 0),
    CONSTRAINT fk_metric_measurements_recorded_by_users FOREIGN KEY(recorded_by) REFERENCES users (id)
);

CREATE INDEX ix_metric_measurement_code_time ON metric_measurements (metric_code, measured_at);

ALTER TABLE metric_measurements ENABLE ROW LEVEL SECURITY;

ALTER TABLE metric_measurements FORCE ROW LEVEL SECURITY;

CREATE POLICY metric_read ON metric_measurements FOR SELECT USING (current_setting('app.is_system',true)='true' AND EXISTS(SELECT 1 FROM users WHERE id=current_setting('app.user_id',true) AND active AND global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER')));

CREATE POLICY metric_insert ON metric_measurements FOR INSERT WITH CHECK (current_setting('app.is_system',true)='true' AND EXISTS(SELECT 1 FROM users WHERE id=current_setting('app.user_id',true) AND active AND global_role='SUPER_ADMIN'));

CREATE FUNCTION metric_history_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Metric history is append-only'; END $$;

CREATE TRIGGER metric_history_immutable BEFORE UPDATE OR DELETE ON metric_measurements FOR EACH ROW EXECUTE FUNCTION metric_history_immutable();

UPDATE alembic_version SET version_num='0050_metrics_marketing_ai' WHERE alembic_version.version_num = '0049_ai_provider_settings';

COMMIT;

