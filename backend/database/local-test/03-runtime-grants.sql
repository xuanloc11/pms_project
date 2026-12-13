DO $$ BEGIN
IF current_database() !~ '^pms_test_' THEN
    RAISE EXCEPTION 'This script requires a dedicated pms_test_ database';
END IF;
END $$;

GRANT USAGE ON SCHEMA public TO pms_test_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO pms_test_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO pms_test_app;
REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM pms_test_app;
GRANT SELECT ON alembic_version TO pms_test_app;
REVOKE ALL ON marketing_schema_versions FROM pms_test_app;
