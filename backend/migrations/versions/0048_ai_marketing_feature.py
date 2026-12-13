"""Integrate landing builder with the shared, overrideable feature catalog."""

from alembic import op

revision = "0048_ai_marketing_feature"
down_revision = "0047_room_rate_plans"
branch_labels = None
depends_on = None

# Historical codes remain valid, even when their management UI is hidden.
OLD_CODES = (
    "DASHBOARD",
    "ROOM_DIAGRAM",
    "RESERVATION_VIEW",
    "RESERVATION_CREATE",
    "TAPE_CHART",
    "ARI_MANAGEMENT",
    "HOUSEKEEPING",
    "POS_SALES",
    "CASHBOOK",
    "REPORTS_BASIC",
    "OTA_SYNC",
    "REPORTS_ADVANCED",
    "INVENTORY_WAREHOUSE",
    "MULTI_CURRENCY",
    "VOUCHER_PROMO",
    "API_EXTERNAL",
)


def checks(codes):
    expression = "code IN (" + ",".join("'" + code + "'" for code in codes) + ")"
    for table in ("feature_controls", "tenant_feature_overrides"):
        op.drop_constraint(op.f(f"ck_{table}_known_code"), table, type_="check")
        op.create_check_constraint("known_code", table, expression)


def upgrade():
    checks((*OLD_CODES, "AI_MARKETING_PAGES"))


def downgrade():
    # Refuse instead of silently deleting operator feature decisions.
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM feature_controls WHERE code='AI_MARKETING_PAGES') OR EXISTS (SELECT 1 FROM tenant_feature_overrides WHERE code='AI_MARKETING_PAGES') THEN RAISE EXCEPTION 'AI feature decisions exist; export and remove explicitly before downgrade'; END IF; END $$"
    )
    checks(OLD_CODES)
