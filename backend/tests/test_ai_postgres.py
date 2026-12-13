"""AI HTTP and shared feature boundaries on the actual restricted PostgreSQL role."""

from sqlalchemy import select

from pms_api.extensions import db
from pms_api.marketing.documents import CHECKLIST
from pms_api.marketing.models import MarketingPage, MarketingPublication, MarketingRevision
from pms_api.security import set_context
from tests.domain_fixture import DomainTestCase


class AIPostgresTests(DomainTestCase):
    def test_measurement_history_is_append_only_and_admin_scoped(self):
        from datetime import UTC, datetime

        from sqlalchemy import update

        from pms_api.core_models import MetricMeasurement

        path = "/api/admin/metrics"
        self.assertEqual(self.request("GET", path).status_code, 403)
        admin, headers = self.login("admin@test.local")
        body = {
            "runId": "pg-metric-run",
            "metricCode": "M04",
            "environment": "synthetic_pg",
            "status": "passed",
            "measuredAt": datetime.now(UTC).isoformat(),
            "value": 100,
            "unit": "percent",
            "total": 50,
            "passed": 50,
            "failed": 0,
            "skipped": 0,
            "evidence": {
                "kind": "integration",
                "sha256": "a" * 64,
                "note": "Synthetic API persistence test; not acceptance evidence",
                "limitations": [],
            },
        }
        saved = self.request("POST", path, body, client=admin, headers=headers)
        self.assertEqual(saved.status_code, 200, saved.json)
        replay = self.request("POST", path, body, client=admin, headers=headers)
        self.assertEqual(saved.json, replay.json)
        self.assertEqual(
            self.request(
                "POST", path, {**body, "value": 99}, client=admin, headers=headers
            ).status_code,
            409,
        )
        manager, mheaders = self.login("manager@test.local")
        summary = self.request("GET", path, client=manager, headers=mheaders)
        self.assertEqual(summary.status_code, 200, summary.json)
        self.assertEqual(summary.json["summary"]["passed"], 1)
        self.assertEqual(summary.json["summary"]["not_verified"], 21)
        self.assertEqual(
            self.request("POST", path, body, client=manager, headers=mheaders).status_code, 403
        )
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            self.assertEqual(db.session.scalars(select(MetricMeasurement)).all(), [])
            changed = db.session.execute(update(MetricMeasurement).values(status="failed"))
            self.assertEqual(changed.rowcount, 0)
            db.session.rollback()

    def test_marketing_ai_switch_uses_encrypted_admin_key_and_preserves_chatbot(self):
        from unittest.mock import patch

        from cryptography.fernet import Fernet

        admin, headers = self.login("admin@test.local")
        chatbot = "/api/admin/ai/chatbot"
        marketing = "/api/admin/ai/marketing"
        with patch.dict(
            self.app.config, {"AI_SETTINGS_ENCRYPTION_KEY": Fernet.generate_key().decode()}
        ):
            body = {
                "enabled": True,
                "model": "fixture-model",
                "dailyLimit": 20,
                "version": 0,
                "apiKey": "synthetic-shared-key",
            }
            first = self.request("PUT", chatbot, body, client=admin, headers=headers)
            self.assertEqual(first.status_code, 200, first.json)
            reused = {**body, "apiKey": "", "useChatbotKey": True}
            configured = self.request("PUT", marketing, reused, client=admin, headers=headers)
            self.assertEqual(configured.status_code, 200, configured.json)
            self.assertTrue(configured.json["apiKeyConfigured"])
            self.assertNotIn("synthetic-shared-key", configured.get_data(as_text=True))
            self.assertEqual(self.request("GET", marketing).status_code, 403)
            owner_config = self.api("GET", "/templates")
            self.assertTrue(owner_config.json["aiAvailable"], owner_config.json)
            disabled = {
                **reused,
                "version": configured.json["version"],
                "enabled": False,
                "useChatbotKey": False,
            }
            self.assertEqual(
                self.request("PUT", marketing, disabled, client=admin, headers=headers).status_code,
                200,
            )
            self.assertFalse(self.api("GET", "/templates").json["aiAvailable"])
            self.assertTrue(
                self.request("GET", chatbot, client=admin, headers=headers).json["enabled"]
            )

    def test_workspace_quick_context_is_authorized_scoped_and_has_no_guest_data(self):
        from unittest.mock import patch

        from pms_api.chatbot import service

        path = f"/api/tenants/{self.tenant_id}/workspace"
        with patch.object(service, "complete") as provider:
            response = self.request("GET", path)
            self.assertEqual(response.status_code, 200, response.json)
            context = response.json["chatbotWorkspace"]
            self.assertEqual(context["tenantId"], self.tenant_id)
            self.assertEqual(context["actorId"], self.owner_id)
            self.assertEqual(context["metrics"]["roomsTotal"], 2)
            self.assertEqual(context["metrics"]["bookingsInHouse"], 0)
            self.assertNotIn("guests", context)
            self.assertNotIn("ledger", context)
            self.assertEqual(context["source"], path)
            hk, headers = self.login("hk@test.local")
            response = self.request("GET", path, client=hk, headers=headers)
            self.assertEqual(response.status_code, 200, response.json)
            context = response.json["chatbotWorkspace"]
            self.assertNotIn("bookingsInHouse", context["metrics"])
            self.assertIsNone(context["reportPeriod"])
            other, headers = self.login("owner-b@test.local")
            self.assertEqual(
                self.request("GET", path, client=other, headers=headers).status_code, 403
            )
        provider.assert_not_called()

    def test_chatbot_settings_are_super_admin_only_and_encrypted(self):
        from unittest.mock import patch

        from cryptography.fernet import Fernet

        from pms_api.core_models import AIProviderSettings

        endpoint = "/api/admin/ai/chatbot"
        self.assertEqual(self.request("GET", endpoint).status_code, 403)
        manager, manager_headers = self.login("manager@test.local")
        self.assertEqual(
            self.request("GET", endpoint, client=manager, headers=manager_headers).status_code, 403
        )
        admin, headers = self.login("admin@test.local")
        with patch.dict(
            self.app.config, {"AI_SETTINGS_ENCRYPTION_KEY": Fernet.generate_key().decode()}
        ):
            response = self.request("GET", endpoint, client=admin, headers=headers)
            self.assertEqual(response.status_code, 200, response.json)
            body = {
                "enabled": True,
                "model": "fixture-model",
                "dailyLimit": 17,
                "version": response.json["version"],
                "apiKey": "synthetic-secret-only",
            }
            self.assertEqual(self.request("PUT", endpoint, body).status_code, 403)
            saved = self.request("PUT", endpoint, body, client=admin, headers=headers)
            self.assertEqual(saved.status_code, 200, saved.json)
            self.assertNotIn("synthetic-secret-only", saved.get_data(as_text=True))
            self.assertTrue(saved.json["apiKeyConfigured"])
            self.assertEqual(
                self.request("PUT", endpoint, body, client=admin, headers=headers).status_code, 409
            )
            tenant_config = self.request("GET", f"/api/tenants/{self.tenant_id}/chatbot/config")
            self.assertTrue(tenant_config.json["available"], tenant_config.json)
            self.assertEqual(tenant_config.json["dailyLimit"], 17)
            self.assertNotIn("model", tenant_config.json)
            self.assertNotIn("apiKey", tenant_config.json)
            self.assertEqual(
                self.request(
                    "PATCH", f"/api/tenants/{self.tenant_id}/settings", {"chatbotEnabled": False}
                ).status_code,
                422,
            )
            with self.app.app_context():
                set_context("admin", is_system=True)
                row = db.session.get(AIProviderSettings, "chatbot")
                self.assertNotIn("synthetic-secret-only", row.key_ciphertext)
                db.session.rollback()
                # Forging only the system GUC must not grant an Owner permission
                # to update this global table; the RLS policy checks the user role.
                from sqlalchemy import update

                set_context(self.owner_id, self.tenant_id, is_system=True)
                changed = db.session.execute(update(AIProviderSettings).values(enabled=False))
                self.assertEqual(changed.rowcount, 0)
                db.session.rollback()
            disabled = {**body, "version": saved.json["version"], "enabled": False, "apiKey": ""}
            self.assertEqual(
                self.request("PUT", endpoint, disabled, client=admin, headers=headers).status_code,
                200,
            )
            self.assertFalse(
                self.request("GET", f"/api/tenants/{self.tenant_id}/chatbot/config").json[
                    "available"
                ]
            )

    def api(self, method, path, body=None, **kwargs):
        return self.request(method, "/marketing" + path, body, **kwargs)

    def ready_page(self, name):
        response = self.api(
            "POST", "/pages", {"name": name, "templateId": "hotel"}, key="create-" + name
        )
        self.assertEqual(response.status_code, 201, response.json)
        page = response.json
        document = page["document"]
        document["seo"]["description"] = "Synthetic approved hotel information"
        document["cta"]["url"] = "tel:+84901234567"
        for block in document["sections"]:
            block["body"] = "Synthetic approved public information"
        response = self.api(
            "POST",
            f"/pages/{page['id']}/revisions",
            {
                "expectedVersion": page["version"],
                "baseRevisionId": page["workingRevisionId"],
                "document": document,
            },
            key="save-" + name,
        )
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def publish_page(self, page, name):
        response = self.api(
            "POST",
            f"/pages/{page['id']}/review-requests",
            {"expectedVersion": page["version"]},
            key="preview-" + name,
        )
        self.assertEqual(response.status_code, 200, response.json)
        artifact = response.json
        response = self.api(
            "POST",
            f"/pages/{page['id']}/reviews",
            {
                "expectedVersion": page["version"],
                "artifactId": artifact["artifactId"],
                "manifestHash": artifact["manifestHash"],
                "decision": "approved",
                "checklist": dict.fromkeys(CHECKLIST, True),
                "note": "",
            },
            key="review-" + name,
        )
        self.assertEqual(response.status_code, 200, response.json)
        page = response.json
        response = self.api(
            "POST",
            f"/pages/{page['id']}/publish",
            {
                "expectedVersion": page["version"],
                "expectedPublishedReleaseId": page["publishedReleaseId"],
                "approvalId": page["review"]["id"],
                "manifestHash": artifact["manifestHash"],
            },
            key="publish-" + name,
        )
        self.assertEqual(response.status_code, 200, response.json)
        return response.json, artifact

    def test_real_csrf_role_and_cross_tenant_boundaries(self):
        self.assertEqual(self.api("GET", "/templates").status_code, 200)
        self.assertEqual(
            self.api(
                "POST", "/pages", {"name": "CSRF", "templateId": "hotel"}, headers={}
            ).status_code,
            403,
        )
        other, headers = self.login("owner-b@test.local")
        self.assertEqual(
            self.api("GET", "/templates", client=other, headers=headers).status_code, 403
        )
        front, headers = self.login("frontdesk@test.local")
        self.assertEqual(
            self.api("GET", "/templates", client=front, headers=headers).status_code, 403
        )

    def test_global_disable_wins_over_a_tenant_override_through_actual_http(self):
        manager, manager_headers = self.login("manager@test.local")
        admin, admin_headers = self.login("admin@test.local")
        path = f"/api/tenants/{self.tenant_id}/feature-overrides/AI_MARKETING_PAGES"
        response = self.request(
            "PUT", path, {"enabled": False}, client=manager, headers=manager_headers
        )
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.api("GET", "/templates").status_code, 403)
        response = self.request(
            "PUT", path, {"enabled": True}, client=manager, headers=manager_headers
        )
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.api("GET", "/templates").status_code, 200)
        response = self.request(
            "PATCH",
            "/api/features/AI_MARKETING_PAGES",
            {"enabledGlobal": False},
            client=admin,
            headers=admin_headers,
        )
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.api("GET", "/templates").status_code, 403)

    def test_two_real_publications_keep_one_snapshot_and_rls_hides_other_tenant(self):
        first = self.ready_page("first")
        published, artifact = self.publish_page(first, "first")
        old_url = published["publishedUrl"]
        self.assertEqual(
            self.app.test_client().get(old_url).get_data(as_text=True), artifact["html"]
        )
        second = self.ready_page("second")
        latest, _ = self.publish_page(second, "second")
        self.assertEqual(self.app.test_client().get(old_url).status_code, 404)
        self.assertEqual(self.app.test_client().get(latest["publishedUrl"]).status_code, 200)
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            self.assertEqual(len(db.session.scalars(select(MarketingPublication)).all()), 1)
            db.session.rollback()
            set_context("owner-b", self.other_tenant_id)
            self.assertEqual(db.session.scalars(select(MarketingPage)).all(), [])
            self.assertEqual(db.session.scalars(select(MarketingRevision)).all(), [])

    def test_background_generation_rechecks_feature_without_request_context(self):
        from unittest.mock import Mock, patch

        from pms_api.marketing.generation import process_one

        page = self.ready_page("worker")
        with patch.dict(
            self.app.config,
            {"MARKETING_AI_API_KEY": "fixture-only", "MARKETING_AI_MODEL": "fixture-model"},
        ):
            response = self.api(
                "POST",
                f"/pages/{page['id']}/generations",
                {
                    "expectedVersion": page["version"],
                    "prompt": "Arrange the approved public information",
                    "baseRevisionId": page["workingRevisionId"],
                },
                key="queue-worker",
            )
            self.assertEqual(response.status_code, 202, response.json)
            job = response.json
            provider = Mock(return_value=(page["document"], None))
            with self.app.app_context():
                self.assertTrue(process_one(self.tenant_id, provider=provider))
            provider.assert_called_once()
            response = self.api("GET", f"/generation-jobs/{job['id']}")
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(response.json["status"], "succeeded", response.json)
