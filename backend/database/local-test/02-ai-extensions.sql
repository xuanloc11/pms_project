-- Generated from the actual AI schema installers. Fresh database only.
DO $$ BEGIN
IF current_database() !~ '^pms_test_' THEN
    RAISE EXCEPTION 'This script requires a dedicated pms_test_ database';
END IF;
END $$;
BEGIN;
SELECT pg_advisory_xact_lock(74190019);

CREATE TABLE chatbot_requests (
	id VARCHAR(40) NOT NULL, 
	tenant_id VARCHAR(40) NOT NULL, 
	user_id VARCHAR(40) NOT NULL, 
	intent VARCHAR(100) NOT NULL, 
	input_hash VARCHAR(64) NOT NULL, 
	model VARCHAR(120) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	answer TEXT, 
	error_code VARCHAR(50), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_chatbot_requests PRIMARY KEY (id), 
	CONSTRAINT uq_chatbot_requests_tenant_id_user_id_intent UNIQUE (tenant_id, user_id, intent), 
	CONSTRAINT ck_chatbot_requests_chat_status CHECK (status IN ('running','completed','failed','unknown')), 
	CONSTRAINT fk_chatbot_requests_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	CONSTRAINT fk_chatbot_requests_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_chatbot_actor_time ON chatbot_requests (tenant_id, user_id, created_at);

ALTER TABLE chatbot_requests ENABLE ROW LEVEL SECURITY;

ALTER TABLE chatbot_requests FORCE ROW LEVEL SECURITY;

CREATE POLICY chatbot_actor ON chatbot_requests USING ((tenant_id = nullif(current_setting('app.tenant_id',true),'')
            AND user_id = nullif(current_setting('app.user_id',true),'') AND EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=chatbot_requests.tenant_id AND m.user_id=chatbot_requests.user_id
            AND m.active AND u.active))) WITH CHECK ((tenant_id = nullif(current_setting('app.tenant_id',true),'')
            AND user_id = nullif(current_setting('app.user_id',true),'') AND EXISTS (
            SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
            WHERE m.tenant_id=chatbot_requests.tenant_id AND m.user_id=chatbot_requests.user_id
            AND m.active AND u.active)));

GRANT SELECT, INSERT, UPDATE, DELETE ON chatbot_requests TO pms_test_app;

SELECT pg_advisory_xact_lock(74190018);

CREATE TABLE IF NOT EXISTS marketing_schema_versions (
            version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now());

REVOKE ALL ON marketing_schema_versions FROM pms_test_app;

SELECT max(version) FROM marketing_schema_versions;

CREATE TABLE marketing_assets (
	data BYTEA NOT NULL, 
	checksum VARCHAR(64) NOT NULL, 
	content_type VARCHAR(40) NOT NULL, 
	width INTEGER NOT NULL, 
	height INTEGER NOT NULL, 
	id VARCHAR(40) NOT NULL, 
	tenant_id VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_marketing_assets PRIMARY KEY (id), 
	CONSTRAINT uq_marketing_assets_tenant_id_checksum UNIQUE (tenant_id, checksum), 
	CONSTRAINT fk_marketing_assets_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_marketing_assets_tenant_id ON marketing_assets (tenant_id);

CREATE TABLE marketing_sites (
	public_slug VARCHAR(80) NOT NULL, 
	brand JSONB NOT NULL, 
	version INTEGER NOT NULL, 
	id VARCHAR(40) NOT NULL, 
	tenant_id VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_marketing_sites PRIMARY KEY (id), 
	CONSTRAINT uq_marketing_sites_tenant_id UNIQUE (tenant_id), 
	CONSTRAINT uq_marketing_sites_tenant_id_id UNIQUE (tenant_id, id), 
	CONSTRAINT uq_marketing_sites_public_slug UNIQUE (public_slug), 
	CONSTRAINT fk_marketing_sites_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_marketing_sites_tenant_id ON marketing_sites (tenant_id);

CREATE TABLE marketing_pages (
	site_id VARCHAR(40) NOT NULL, 
	name VARCHAR(160) NOT NULL, 
	version INTEGER NOT NULL, 
	revision_number INTEGER NOT NULL, 
	working_revision_id VARCHAR(40), 
	published_release_id VARCHAR(40), 
	published_slug VARCHAR(80), 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(40) NOT NULL, 
	tenant_id VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_marketing_pages PRIMARY KEY (id), 
	CONSTRAINT uq_marketing_pages_tenant_id_id UNIQUE (tenant_id, id), 
	CONSTRAINT uq_marketing_pages_site_id_published_slug UNIQUE (site_id, published_slug), 
	CONSTRAINT fk_marketing_pages_tenant_id_site_id_marketing_sites FOREIGN KEY(tenant_id, site_id) REFERENCES marketing_sites (tenant_id, id), 
	CONSTRAINT ck_marketing_pages_positive_version CHECK (version > 0 AND revision_number >= 0), 
	CONSTRAINT fk_marketing_pages_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_marketing_pages_tenant_id ON marketing_pages (tenant_id);

CREATE TABLE marketing_revisions (
	number INTEGER NOT NULL, 
	document JSONB NOT NULL, 
	content_hash VARCHAR(64) NOT NULL, 
	created_by VARCHAR(40) NOT NULL, 
	source VARCHAR(30) NOT NULL, 
	page_id VARCHAR(40) NOT NULL, 
	id VARCHAR(40) NOT NULL, 
	tenant_id VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_marketing_revisions PRIMARY KEY (id), 
	CONSTRAINT uq_marketing_revisions_tenant_id_page_id_id UNIQUE (tenant_id, page_id, id), 
	CONSTRAINT uq_marketing_revisions_page_id_number UNIQUE (page_id, number), 
	CONSTRAINT fk_marketing_revisions_tenant_id_page_id_marketing_pages FOREIGN KEY(tenant_id, page_id) REFERENCES marketing_pages (tenant_id, id), 
	CONSTRAINT fk_marketing_revisions_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_marketing_revisions_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_marketing_revisions_tenant_id ON marketing_revisions (tenant_id);

CREATE TABLE marketing_intents (
	actor_id VARCHAR(40) NOT NULL, 
	key VARCHAR(100) NOT NULL, 
	operation VARCHAR(40) NOT NULL, 
	input_hash VARCHAR(64) NOT NULL, 
	response JSONB NOT NULL, 
	page_id VARCHAR(40) NOT NULL, 
	id VARCHAR(40) NOT NULL, 
	tenant_id VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_marketing_intents PRIMARY KEY (id), 
	CONSTRAINT uq_marketing_intents_tenant_id_actor_id_key UNIQUE (tenant_id, actor_id, key), 
	CONSTRAINT fk_marketing_intents_tenant_id_page_id_marketing_pages FOREIGN KEY(tenant_id, page_id) REFERENCES marketing_pages (tenant_id, id), 
	CONSTRAINT fk_marketing_intents_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id), 
	CONSTRAINT fk_marketing_intents_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_marketing_intents_tenant_id ON marketing_intents (tenant_id);

CREATE TABLE marketing_render_artifacts (
	revision_id VARCHAR(40) NOT NULL, 
	manifest_hash VARCHAR(64) NOT NULL, 
	renderer_version VARCHAR(30) NOT NULL, 
	html TEXT NOT NULL, 
	public_path VARCHAR(240) NOT NULL, 
	page_id VARCHAR(40) NOT NULL, 
	id VARCHAR(40) NOT NULL, 
	tenant_id VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_marketing_render_artifacts PRIMARY KEY (id), 
	CONSTRAINT uq_marketing_render_artifacts_tenant_id_page_id_revision_id_id UNIQUE (tenant_id, page_id, revision_id, id), 
	CONSTRAINT uq_marketing_render_artifacts_page_id_revision_id_manifest_hash UNIQUE (page_id, revision_id, manifest_hash), 
	CONSTRAINT fk_marketing_render_artifacts_tenant_id_page_id_revisio_0c15 FOREIGN KEY(tenant_id, page_id, revision_id) REFERENCES marketing_revisions (tenant_id, page_id, id), 
	CONSTRAINT fk_marketing_render_artifacts_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_marketing_render_artifacts_tenant_id ON marketing_render_artifacts (tenant_id);

CREATE TABLE marketing_generation_jobs (
	base_revision_id VARCHAR(40) NOT NULL, 
	requested_by VARCHAR(40) NOT NULL, 
	input_snapshot JSONB NOT NULL, 
	input_hash VARCHAR(64) NOT NULL, 
	idempotency_key VARCHAR(100) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	lease_token VARCHAR(40), 
	lease_until TIMESTAMP WITH TIME ZONE, 
	result JSONB, 
	usage JSONB, 
	error_code VARCHAR(50), 
	applied_revision_id VARCHAR(40), 
	page_id VARCHAR(40) NOT NULL, 
	id VARCHAR(40) NOT NULL, 
	tenant_id VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_marketing_generation_jobs PRIMARY KEY (id), 
	CONSTRAINT uq_marketing_generation_jobs_tenant_id_requested_by_ide_a53a UNIQUE (tenant_id, requested_by, idempotency_key), 
	CONSTRAINT fk_marketing_generation_jobs_tenant_id_page_id_marketing_pages FOREIGN KEY(tenant_id, page_id) REFERENCES marketing_pages (tenant_id, id), 
	CONSTRAINT fk_marketing_generation_jobs_tenant_id_page_id_base_rev_6a29 FOREIGN KEY(tenant_id, page_id, base_revision_id) REFERENCES marketing_revisions (tenant_id, page_id, id), 
	CONSTRAINT ck_marketing_generation_jobs_job_status CHECK (status IN ('queued','running','succeeded','failed','unknown','cancelled')), 
	CONSTRAINT fk_marketing_generation_jobs_requested_by_users FOREIGN KEY(requested_by) REFERENCES users (id), 
	CONSTRAINT fk_marketing_generation_jobs_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_marketing_generation_jobs_tenant_id ON marketing_generation_jobs (tenant_id);

CREATE TABLE marketing_reviews (
	revision_id VARCHAR(40) NOT NULL, 
	artifact_id VARCHAR(40) NOT NULL, 
	manifest_hash VARCHAR(64) NOT NULL, 
	decision VARCHAR(30) NOT NULL, 
	checklist JSONB NOT NULL, 
	note TEXT NOT NULL, 
	actor_id VARCHAR(40) NOT NULL, 
	page_id VARCHAR(40) NOT NULL, 
	id VARCHAR(40) NOT NULL, 
	tenant_id VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_marketing_reviews PRIMARY KEY (id), 
	CONSTRAINT uq_marketing_reviews_tenant_id_page_id_revision_id_arti_85da UNIQUE (tenant_id, page_id, revision_id, artifact_id, id), 
	CONSTRAINT fk_marketing_reviews_tenant_id_page_id_revision_id_arti_4c3c FOREIGN KEY(tenant_id, page_id, revision_id, artifact_id) REFERENCES marketing_render_artifacts (tenant_id, page_id, revision_id, id), 
	CONSTRAINT ck_marketing_reviews_review_decision CHECK (decision IN ('approved','changes_requested')), 
	CONSTRAINT fk_marketing_reviews_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id), 
	CONSTRAINT fk_marketing_reviews_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_marketing_reviews_tenant_id ON marketing_reviews (tenant_id);

CREATE TABLE marketing_releases (
	revision_id VARCHAR(40) NOT NULL, 
	artifact_id VARCHAR(40) NOT NULL, 
	approval_id VARCHAR(40) NOT NULL, 
	published_slug VARCHAR(80) NOT NULL, 
	created_by VARCHAR(40) NOT NULL, 
	page_id VARCHAR(40) NOT NULL, 
	id VARCHAR(40) NOT NULL, 
	tenant_id VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_marketing_releases PRIMARY KEY (id), 
	CONSTRAINT uq_marketing_releases_tenant_id_page_id_id UNIQUE (tenant_id, page_id, id), 
	CONSTRAINT uq_marketing_releases_page_id_approval_id UNIQUE (page_id, approval_id), 
	CONSTRAINT fk_marketing_releases_tenant_id_page_id_revision_id_art_312d FOREIGN KEY(tenant_id, page_id, revision_id, artifact_id, approval_id) REFERENCES marketing_reviews (tenant_id, page_id, revision_id, artifact_id, id), 
	CONSTRAINT fk_marketing_releases_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_marketing_releases_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_marketing_releases_tenant_id ON marketing_releases (tenant_id);

CREATE TABLE marketing_publications (
	site_slug VARCHAR(80) NOT NULL, 
	page_slug VARCHAR(80) NOT NULL, 
	release_id VARCHAR(40) NOT NULL, 
	html TEXT NOT NULL, 
	etag VARCHAR(64) NOT NULL, 
	page_id VARCHAR(40) NOT NULL, 
	id VARCHAR(40) NOT NULL, 
	tenant_id VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	CONSTRAINT pk_marketing_publications PRIMARY KEY (id), 
	CONSTRAINT uq_marketing_publication_tenant UNIQUE (tenant_id), 
	CONSTRAINT uq_marketing_publications_tenant_id_page_id UNIQUE (tenant_id, page_id), 
	CONSTRAINT uq_marketing_publications_site_slug_page_slug UNIQUE (site_slug, page_slug), 
	CONSTRAINT fk_marketing_publications_tenant_id_page_id_release_id__5d5a FOREIGN KEY(tenant_id, page_id, release_id) REFERENCES marketing_releases (tenant_id, page_id, id), 
	CONSTRAINT fk_marketing_publications_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);

CREATE INDEX ix_marketing_publications_tenant_id ON marketing_publications (tenant_id);

ALTER TABLE marketing_pages ADD CONSTRAINT fk_marketing_page_working_revision FOREIGN KEY(tenant_id, id, working_revision_id) REFERENCES marketing_revisions (tenant_id, page_id, id);

ALTER TABLE marketing_pages ADD CONSTRAINT fk_marketing_page_published_release FOREIGN KEY(tenant_id, id, published_release_id) REFERENCES marketing_releases (tenant_id, page_id, id);

CREATE OR REPLACE FUNCTION marketing_reject_mutation()
            RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
            RAISE EXCEPTION 'Marketing history is immutable' USING ERRCODE='42501'; END $$;

ALTER TABLE marketing_assets ENABLE ROW LEVEL SECURITY;

ALTER TABLE marketing_assets FORCE ROW LEVEL SECURITY;

CREATE POLICY marketing_tenant ON marketing_assets USING ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_assets.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER')))) WITH CHECK ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_assets.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER'))));

GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_assets TO pms_test_app;

CREATE TRIGGER marketing_immutable BEFORE UPDATE OR DELETE
                    ON marketing_assets FOR EACH ROW EXECUTE FUNCTION marketing_reject_mutation();

ALTER TABLE marketing_sites ENABLE ROW LEVEL SECURITY;

ALTER TABLE marketing_sites FORCE ROW LEVEL SECURITY;

CREATE POLICY marketing_tenant ON marketing_sites USING ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_sites.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER')))) WITH CHECK ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_sites.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER'))));

GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_sites TO pms_test_app;

ALTER TABLE marketing_pages ENABLE ROW LEVEL SECURITY;

ALTER TABLE marketing_pages FORCE ROW LEVEL SECURITY;

CREATE POLICY marketing_tenant ON marketing_pages USING ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_pages.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER')))) WITH CHECK ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_pages.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER'))));

GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_pages TO pms_test_app;

ALTER TABLE marketing_revisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE marketing_revisions FORCE ROW LEVEL SECURITY;

CREATE POLICY marketing_tenant ON marketing_revisions USING ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_revisions.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER')))) WITH CHECK ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_revisions.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER'))));

GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_revisions TO pms_test_app;

CREATE TRIGGER marketing_immutable BEFORE UPDATE OR DELETE
                    ON marketing_revisions FOR EACH ROW EXECUTE FUNCTION marketing_reject_mutation();

ALTER TABLE marketing_render_artifacts ENABLE ROW LEVEL SECURITY;

ALTER TABLE marketing_render_artifacts FORCE ROW LEVEL SECURITY;

CREATE POLICY marketing_tenant ON marketing_render_artifacts USING ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_render_artifacts.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER')))) WITH CHECK ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_render_artifacts.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER'))));

GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_render_artifacts TO pms_test_app;

CREATE TRIGGER marketing_immutable BEFORE UPDATE OR DELETE
                    ON marketing_render_artifacts FOR EACH ROW EXECUTE FUNCTION marketing_reject_mutation();

ALTER TABLE marketing_reviews ENABLE ROW LEVEL SECURITY;

ALTER TABLE marketing_reviews FORCE ROW LEVEL SECURITY;

CREATE POLICY marketing_tenant ON marketing_reviews USING ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_reviews.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER')))) WITH CHECK ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_reviews.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER'))));

GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_reviews TO pms_test_app;

CREATE TRIGGER marketing_immutable BEFORE UPDATE OR DELETE
                    ON marketing_reviews FOR EACH ROW EXECUTE FUNCTION marketing_reject_mutation();

ALTER TABLE marketing_releases ENABLE ROW LEVEL SECURITY;

ALTER TABLE marketing_releases FORCE ROW LEVEL SECURITY;

CREATE POLICY marketing_tenant ON marketing_releases USING ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_releases.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER')))) WITH CHECK ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_releases.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER'))));

GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_releases TO pms_test_app;

CREATE TRIGGER marketing_immutable BEFORE UPDATE OR DELETE
                    ON marketing_releases FOR EACH ROW EXECUTE FUNCTION marketing_reject_mutation();

ALTER TABLE marketing_publications ENABLE ROW LEVEL SECURITY;

ALTER TABLE marketing_publications FORCE ROW LEVEL SECURITY;

CREATE POLICY marketing_tenant ON marketing_publications USING ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_publications.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER')))) WITH CHECK ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_publications.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER'))));

CREATE POLICY marketing_public_read ON marketing_publications FOR SELECT USING (true);

GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_publications TO pms_test_app;

ALTER TABLE marketing_intents ENABLE ROW LEVEL SECURITY;

ALTER TABLE marketing_intents FORCE ROW LEVEL SECURITY;

CREATE POLICY marketing_tenant ON marketing_intents USING ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_intents.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER')))) WITH CHECK ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_intents.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER'))));

GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_intents TO pms_test_app;

ALTER TABLE marketing_generation_jobs ENABLE ROW LEVEL SECURITY;

ALTER TABLE marketing_generation_jobs FORCE ROW LEVEL SECURITY;

CREATE POLICY marketing_tenant ON marketing_generation_jobs USING ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_generation_jobs.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER')))) WITH CHECK ((tenant_id = nullif(current_setting('app.tenant_id',true),'') AND (
                nullif(current_setting('app.user_id',true),'') IS NULL OR EXISTS (
                SELECT 1 FROM tenant_users m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=marketing_generation_jobs.tenant_id
                AND m.user_id=nullif(current_setting('app.user_id',true),'')
                AND m.active AND u.active AND m.role='HOTEL_OWNER'))));

CREATE POLICY marketing_worker_discovery ON marketing_generation_jobs
                    FOR SELECT USING (coalesce(current_setting('app.is_service',true),'')='true');

GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_generation_jobs TO pms_test_app;

REVOKE ALL ON marketing_schema_versions FROM PUBLIC;

INSERT INTO marketing_schema_versions(version) VALUES (2);
COMMIT;
