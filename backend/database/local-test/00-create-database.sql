-- Run with psql as a local PostgreSQL administrator, connected to postgres.
\set ON_ERROR_STOP on
DO $$ BEGIN
    IF current_database() <> 'postgres' THEN
        RAISE EXCEPTION 'Connect to the local postgres maintenance database first';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pms_test_app') THEN
        CREATE ROLE pms_test_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    ELSIF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pms_test_app' AND (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication OR NOT rolcanlogin)) THEN
        RAISE EXCEPTION 'pms_test_app must be a LOGIN role without superuser, bypass RLS, database/role creation or replication privileges';
    END IF;
END $$;
-- psql prompts privately; no password is stored in this repository or SQL file.
\password pms_test_app
CREATE DATABASE pms_test_local;
REVOKE ALL ON DATABASE pms_test_local FROM PUBLIC;
GRANT CONNECT ON DATABASE pms_test_local TO pms_test_app;
\connect pms_test_local
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE EXTENSION IF NOT EXISTS btree_gist;
