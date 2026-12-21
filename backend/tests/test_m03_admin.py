from types import SimpleNamespace as Row

from sqlalchemy import select

from pms_api.admin import application as admin
from pms_api.admin import features_application as features
from pms_api.admin import metrics_application as metrics
from tests.application_fixture import ApplicationCase


class AdminTests(ApplicationCase):
    def setUp(self):
        super().setUp()
        self.port.json_response = lambda value=None, **kwargs: kwargs if value is None else value
        self.port.state.role = "HOTEL_OWNER"
        self.port.date_range = lambda: (None, None)
        self.session = self.sqlite(
            admin, admin.User, admin.Tenant, admin.TenantUser, admin.AuditLog
        )
        for key in ("actor", "staff", "admin"):
            self.session.add(
                admin.User(
                    id=key,
                    name=key,
                    email=key + "@example.org",
                    password_hash="unused",
                    global_role="SUPER_ADMIN" if key == "admin" else "USER",
                )
            )
        for key in ("hotel", "other"):
            self.session.add(admin.Tenant(id=key, name=key))
        self.session.flush()
        self.port.state.user = self.session.get(admin.User, "actor")
        self.quota = self.stub(admin, "ensure_quota")
        self.audit = self.stub(admin, "audit")

    def test_membership_is_scoped_and_reactivation_checks_quota(self):
        self.data.update(userId="staff", role="FRONT_DESK", active=False)
        body, status = admin.handle_create_tenant_user("hotel")
        self.assertEqual((status, body["active"]), (201, False))
        self.quota.assert_called_once_with("hotel", "users", 0)
        self.assert_error(409, "membership_exists", admin.handle_create_tenant_user, "hotel")
        self.assertEqual(admin.tenant_users_json("other"), [])
        self.data = {"active": True, "role": "HOUSEKEEPING"}
        self.assert_error(404, "not_found", admin.handle_update_tenant_user, "other", "staff")
        row = admin.handle_update_tenant_user("hotel", "staff")
        self.assertEqual(
            row["memberships"], [dict(tenantId="hotel", role="HOUSEKEEPING", active=True)]
        )
        self.quota.assert_called_with("hotel", "users")

    def test_only_ordinary_owner_can_grant_and_system_accounts_cannot_join(self):
        self.data.update(userId="admin", role="FRONT_DESK")
        self.assert_error(409, "email_exists", admin.handle_create_tenant_user, "hotel")
        self.port.state.role = "FRONT_DESK"
        self.assert_error(403, "owner_grant_required", admin.handle_create_tenant_user, "hotel")
        self.port.state.role = "HOTEL_OWNER"
        self.port.state.user = self.session.get(admin.User, "admin")
        self.assert_error(403, "owner_grant_required", admin.handle_create_tenant_user, "hotel")
        self.audit.assert_not_called()

    def test_owner_cannot_remove_own_access_or_change_employee_identity(self):
        for key, role in (("actor", "HOTEL_OWNER"), ("staff", "FRONT_DESK")):
            self.session.add(admin.TenantUser(user_id=key, tenant_id="hotel", role=role))
        for key, change, status, code in [
            ("actor", dict(active=False), 403, "self_permissions_locked"),
            ("staff", dict(name="New"), 403, "profile_restricted"),
            ("staff", dict(email="other@example.org"), 422, "email_immutable"),
            ("staff", dict(globalRole="SUPER_ADMIN"), 403, "forbidden"),
            ("staff", dict(active=1), 422, "invalid_membership"),
        ]:
            self.data = change
            self.assert_error(status, code, admin.handle_update_tenant_user, "hotel", key)
        self.audit.assert_not_called()

    def test_existing_profile_cannot_be_overwritten_during_invitation(self):
        self.data.update(email="staff@example.org", name="Replacement", role="FRONT_DESK")
        self.assert_error(403, "profile_restricted", admin.handle_create_tenant_user, "hotel")
        self.data = {"email": "staff@example.org"}
        self.assert_error(422, "invalid_role", admin.handle_create_tenant_user, "hotel")
        self.assertEqual(self.session.get(admin.User, "staff").name, "staff")

    def test_audit_scope_and_pagination(self):
        for tenant, event in [
            ("hotel", "room.blocked"),
            ("other", "room.blocked"),
            ("other", "plan.updated"),
        ]:
            self.session.add(
                admin.AuditLog(
                    tenant_id=tenant,
                    user_id="actor",
                    event=event,
                    entity_type="unit",
                    entity_id="1",
                )
            )
        self.port.request.args = dict(userId="actor", pageSize="1")
        body = admin.handle_tenant_audit("hotel")
        self.assertEqual(body["pagination"]["totalItems"], 1)
        self.assertEqual(body["auditLogs"][0]["userName"], "actor")
        self.assertEqual(body["auditLogs"][0]["tenantId"], "hotel")
        self.assertEqual(
            [r["event"] for r in admin.handle_system_audit()["auditLogs"]], ["plan.updated"]
        )
        for key, value, code in (
            ("tenantId", "other", "invalid_filter"),
            ("event", " ", "invalid_filter"),
            ("page", "0", "invalid_pagination"),
            ("pageSize", "x", "invalid_pagination"),
        ):
            self.port.request.args = {key: value}
            self.assert_error(422, code, admin.handle_tenant_audit, "hotel")

    def test_feature_trial_has_expiry_actor_and_tenant_scoped_revocation(self):
        for model in (features.FeatureControl, features.TenantFeatureOverride):
            model.__table__.create(self.session.bind)
        self.stub(features, "db", new=Row(session=self.session))
        self.stub(
            features, "lock_tenant", side_effect=lambda key: self.session.get(admin.Tenant, key)
        )
        self.stub(features, "audit")
        code = "OTA_SYNC"
        self.data = {"enabled": True, "isTrial": True}
        self.assert_error(422, "invalid_trial", features.handle_put_feature_override, "hotel", code)
        self.data["expiresAt"] = "2030-01-01T00:00:00Z"
        result = features.handle_put_feature_override("hotel", code)
        self.assertEqual(result["featureOverride"]["grantedBy"], "actor")
        self.assertEqual(features.overrides_json("other"), {})
        self.data = {"enabledGlobal": False}
        features.handle_update_feature(code)
        body = features.handle_list_features()
        self.assertFalse(next(x for x in body["features"] if x["code"] == code)["enabledGlobal"])
        self.assertTrue(body["tenantFeatureOverrides"]["hotel"][code]["isTrial"])
        features.handle_delete_feature_override("hotel", code)
        self.assertEqual(features.overrides_json("hotel"), {})


class MeasurementTests(ApplicationCase):
    def setUp(self):
        super().setUp()
        self.session = self.sqlite(metrics, metrics.MetricMeasurement)
        self.audit = self.stub(metrics, "audit")
        self.port.request.method = "POST"
        self.data = dict(
            runId="one",
            metricCode="M03",
            environment="unit",
            status="partial",
            measuredAt="2026-01-01T00:00:00Z",
            value=42,
            unit="percent",
            total=1,
            passed=1,
            failed=0,
            skipped=0,
            evidence=dict(
                kind="unit", sha256="a" * 64, note="synthetic", limitations=["local only"]
            ),
        )

    def test_same_run_is_idempotent_and_conflicting_evidence_cannot_replace_it(self):
        first = metrics.handle_measurements()
        self.assertEqual(metrics.handle_measurements(), first)
        self.audit.assert_called_once()
        self.data["value"] = 43
        self.assert_error(409, "measurement_conflict", metrics.handle_measurements)
        self.assertEqual(self.session.scalar(select(metrics.MetricMeasurement)).value, 42)

    def test_environment_filter_latest_summary_and_chronological_history(self):
        metrics.handle_measurements()
        self.data.update(runId="two", measuredAt="2026-01-02T00:00:00Z", status="failed")
        metrics.handle_measurements()
        self.data.update(
            runId="three", environment="ci", status="partial", measuredAt="2026-01-03T00:00:00Z"
        )
        metrics.handle_measurements()
        self.port.request.method = "GET"
        self.port.request.args = dict(environment="unit", metricCode="M03")
        body = metrics.handle_measurements()
        self.assertEqual([r["runId"] for r in body["history"]], ["one", "two"])
        self.assertEqual([r["runId"] for r in body["latest"]], ["two"])
        self.assertEqual(
            body["summary"],
            dict(failed=1, passed=0, partial=0, not_verified=len(metrics.CATALOG) - 1),
        )
        self.assertEqual(body["environments"], ["ci", "unit"])

    def test_non_admin_cannot_export_live_evidence(self):
        self.port.request.method = "GET"
        self.port.request.args = dict(evidence="ai-live-v1")
        self.port.state.user.global_role = "SYSTEM_MANAGER"
        self.assert_error(403, "forbidden", metrics.handle_measurements)
