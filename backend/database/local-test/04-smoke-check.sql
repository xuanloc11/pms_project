-- Read-only structural checks after 00–03. Does not seed, truncate or modify data.
DO $$
DECLARE missing text;
BEGIN
    IF current_database() !~ '^pms_test_' THEN
        RAISE EXCEPTION 'Use a dedicated pms_test_ database';
    END IF;
    SELECT string_agg(name, ', ') INTO missing
    FROM unnest(ARRAY['tenants','users','tenant_users','reservations','room_rate_plans',
        'metric_measurements','daily_plan_rates','ai_provider_settings','chatbot_requests','marketing_pages','marketing_revisions',
        'marketing_render_artifacts','marketing_reviews','marketing_releases',
        'marketing_publications','marketing_generation_jobs']) AS expected(name)
    WHERE to_regclass(name) IS NULL;
    IF missing IS NOT NULL THEN RAISE EXCEPTION 'Missing tables: %', missing; END IF;
    IF NOT EXISTS (SELECT 1 FROM alembic_version WHERE version_num='0050_metrics_marketing_ai') THEN
        RAISE EXCEPTION 'Unexpected core migration head';
    END IF;
    IF (SELECT max(version) FROM marketing_schema_versions) <> 2 THEN
        RAISE EXCEPTION 'Marketing schema version 2 is required';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_class WHERE relnamespace='public'::regnamespace
        AND (relname IN ('metric_measurements','ai_provider_settings','chatbot_requests') OR relname LIKE 'marketing_%' AND relname <> 'marketing_schema_versions')
        AND relkind='r' AND NOT (relrowsecurity AND relforcerowsecurity)) THEN
        RAISE EXCEPTION 'AI tables must enable and force row security';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='uq_marketing_publication_tenant') THEN
        RAISE EXCEPTION 'One-public-landing-page constraint is missing';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='pms_test_app' AND rolcanlogin AND NOT rolsuper AND NOT rolbypassrls AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication) THEN
        RAISE EXCEPTION 'A restricted pms_test_app runtime role is required';
    END IF;
    IF NOT has_table_privilege('pms_test_app','alembic_version','SELECT')
       OR has_table_privilege('pms_test_app','alembic_version','UPDATE') THEN
        RAISE EXCEPTION 'Runtime must read, but must not mutate, migration version';
    END IF;
    IF has_table_privilege('pms_test_app','marketing_schema_versions','SELECT,INSERT,UPDATE,DELETE') THEN
        RAISE EXCEPTION 'Runtime must not access the marketing schema version ledger';
    END IF;
END $$;
SELECT 'Structural schema checks passed; run the PostgreSQL integration suite to verify behavior' AS result;
