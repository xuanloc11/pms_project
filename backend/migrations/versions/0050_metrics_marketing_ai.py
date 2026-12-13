"""Measured acceptance history and central marketing AI configuration."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0050_metrics_marketing_ai"
down_revision = "0049_ai_provider_settings"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint(
        op.f("ck_ai_provider_settings_singleton"), "ai_provider_settings", type_="check"
    )
    op.create_check_constraint("singleton", "ai_provider_settings", "id IN ('chatbot','marketing')")
    op.create_table(
        "metric_measurements",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("run_id", sa.String(80), nullable=False),
        sa.Column("metric_code", sa.String(8), nullable=False),
        sa.Column("environment", sa.String(80), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Numeric(19, 6)),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("passed", sa.Integer(), nullable=False),
        sa.Column("failed", sa.Integer(), nullable=False),
        sa.Column("skipped", sa.Integer(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("recorded_by", sa.String(40), sa.ForeignKey("users.id"), nullable=False),
        sa.UniqueConstraint("run_id", "metric_code", name="uq_metric_measurement_run_code"),
        sa.CheckConstraint("status IN ('passed','failed','partial','not_verified')", name="status"),
        sa.CheckConstraint(
            "total >= 0 AND passed >= 0 AND failed >= 0 AND skipped >= 0 AND passed + failed + skipped <= total",
            name="counts",
        ),
        sa.CheckConstraint("value IS NULL OR value >= 0", name="value"),
    )
    op.create_index(
        "ix_metric_measurement_code_time", "metric_measurements", ["metric_code", "measured_at"]
    )
    op.execute("ALTER TABLE metric_measurements ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE metric_measurements FORCE ROW LEVEL SECURITY")
    identity = "current_setting('app.is_system',true)='true' AND EXISTS(SELECT 1 FROM users WHERE id=current_setting('app.user_id',true) AND active AND global_role IN ('SUPER_ADMIN','SYSTEM_MANAGER'))"
    writer = "current_setting('app.is_system',true)='true' AND EXISTS(SELECT 1 FROM users WHERE id=current_setting('app.user_id',true) AND active AND global_role='SUPER_ADMIN')"
    op.execute(f"CREATE POLICY metric_read ON metric_measurements FOR SELECT USING ({identity})")
    op.execute(
        f"CREATE POLICY metric_insert ON metric_measurements FOR INSERT WITH CHECK ({writer})"
    )
    op.execute(
        "CREATE FUNCTION metric_history_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Metric history is append-only'; END $$"
    )
    op.execute(
        "CREATE TRIGGER metric_history_immutable BEFORE UPDATE OR DELETE ON metric_measurements FOR EACH ROW EXECUTE FUNCTION metric_history_immutable()"
    )


def downgrade():
    op.execute("ALTER TABLE metric_measurements NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ai_provider_settings NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM metric_measurements) OR EXISTS(SELECT 1 FROM ai_provider_settings WHERE id='marketing') THEN RAISE EXCEPTION 'Export metric/marketing settings before downgrade'; END IF; END $$"
    )
    op.drop_table("metric_measurements")
    op.execute("DROP FUNCTION metric_history_immutable()")
    op.drop_constraint(
        op.f("ck_ai_provider_settings_singleton"), "ai_provider_settings", type_="check"
    )
    op.create_check_constraint("singleton", "ai_provider_settings", "id = 'chatbot'")
    op.execute("ALTER TABLE ai_provider_settings FORCE ROW LEVEL SECURITY")
