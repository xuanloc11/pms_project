"""Store centrally managed chatbot settings and encrypted provider credentials."""

import sqlalchemy as sa
from alembic import op

revision = "0049_ai_provider_settings"
down_revision = "0048_ai_marketing_feature"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_provider_settings",
        sa.Column("id", sa.String(20), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("daily_limit", sa.Integer(), nullable=False),
        sa.Column("key_ciphertext", sa.Text()),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("id = 'chatbot'", name="singleton"),
        sa.CheckConstraint("daily_limit BETWEEN 1 AND 1000", name="daily_limit"),
        sa.CheckConstraint("version > 0", name="version"),
    )
    op.execute("ALTER TABLE ai_provider_settings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ai_provider_settings FORCE ROW LEVEL SECURITY")
    # Internal provider reads need only authenticated context. No HTTP endpoint
    # exposes ciphertext. Writes require the actual active Super Admin identity.
    admin = "current_setting('app.is_system', true)='true' AND EXISTS (SELECT 1 FROM users WHERE id=current_setting('app.user_id', true) AND global_role='SUPER_ADMIN' AND active)"
    op.execute(
        "CREATE POLICY ai_settings_read ON ai_provider_settings FOR SELECT USING (coalesce(current_setting('app.user_id', true),'') <> '')"
    )
    op.execute(
        f"CREATE POLICY ai_settings_insert ON ai_provider_settings FOR INSERT WITH CHECK ({admin})"
    )
    op.execute(
        f"CREATE POLICY ai_settings_update ON ai_provider_settings FOR UPDATE USING ({admin}) WITH CHECK ({admin})"
    )


def downgrade():
    # The owner must see configured rows even without an authenticated request.
    # If the guard raises, Alembic's transaction also restores FORCE RLS.
    op.execute("ALTER TABLE ai_provider_settings NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM ai_provider_settings) THEN RAISE EXCEPTION 'Export AI settings before downgrade'; END IF; END $$"
    )
    op.drop_table("ai_provider_settings")
