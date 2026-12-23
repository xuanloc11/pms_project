"""Exercise queue, history, onboarding and webhook handlers against an isolated local session."""

from datetime import UTC, datetime
from types import SimpleNamespace as Row
from unittest.mock import Mock
from uuid import UUID

from sqlalchemy import select
from werkzeug.datastructures import MultiDict

from pms_api.admin import channex_channels_application as support
from pms_api.channels import application as app
from pms_api.channels import exceptions_application as incidents
from pms_api.channels import history_application as history
from pms_api.channels import onboarding, service, workflow
from pms_api.channels.models import (
    ChannelActionReceipt,
    ChannelBookingReview,
    ChannelConnection,
    ChannelJob,
    ChannelSyncIncident,
)
from pms_api.core_models import TenantUser, User
from tests.application_fixture import ApplicationCase

PROPERTY, REVISION = (str(UUID(int=i)) for i in (1, 2))


class ChannelJobTests(ApplicationCase):
    def setUp(self):
        super().setUp()
        self.session = self.sqlite(
            app,
            ChannelConnection,
            ChannelJob,
            ChannelSyncIncident,
            ChannelActionReceipt,
            ChannelBookingReview,
            User,
            TenantUser,
        )
        for module in (service, history, onboarding, incidents):
            self.stub(module, "db", new=Row(session=self.session))
        self.audit = self.stub(app, "audit")
        self.stub(service, "audit")
        self.stub(onboarding, "audit")
        self.incident_audit = self.stub(incidents, "audit")
        self.stub(onboarding, "g", new=self.port.state)
        self.stub(app, "set_context")
        self.stub(service, "set_context")
        self.entitlements = self.stub(service, "enforce_entitlements")
        self.tenant = self.port.state.tenant
        self.tenant.status = "active"
        self.stub(app, "lock_tenant", return_value=self.tenant)
        self.port.state.auth_session = Row(token_hash="unit-session")
        self.port.request.args = MultiDict()
        self.port.date_range = lambda **kwargs: (None, None)
        self.secret = "x" * 40
        self.port.request.headers = {"X-Channex-Webhook-Secret": self.secret}
        self.port.request.content_length = 100
        self.stub(
            app,
            "load_credentials",
            return_value={"webhookSecret": self.secret, "apiKey": "private-key"},
        )
        self.connection = ChannelConnection(
            tenant_id="hotel",
            environment="staging",
            property_id=PROPERTY,
            actor_id="actor",
            credential_ref="reference",
            webhook_secret_ref="hook-ref",
            active=True,
        )
        self.member = TenantUser(user_id="actor", tenant_id="hotel", role="HOTEL_OWNER")
        self.session.add_all(
            [
                self.connection,
                self.member,
                User(id="actor", name="Owner", email="example@example.org", password_hash="unused"),
            ]
        )
        self.session.flush()
        self.data.update(
            event="booking_new", property_id=PROPERTY, payload={"revision_id": REVISION}
        )

    def test_webhook_replay_queues_one_revision_and_rechecks_owner(self):
        for _ in range(2):
            self.assertEqual(app.handle_webhook("hotel"), ({"accepted": True}, 202))
        job = self.session.scalars(select(ChannelJob)).one()
        self.assertEqual(
            (job.kind, job.payload, job.tenant_id),
            ("pull_bookings", dict(revisionId=REVISION), "hotel"),
        )
        self.entitlements.assert_called_with("channels.write", operation="pull_bookings")
        self.member.active = False
        self.assert_error(403, "channel_actor_revoked", app.handle_webhook, "hotel")
        self.assertEqual(self.entitlements.call_count, 2)

    def test_foreign_property_wrong_secret_and_oversized_body_are_not_queued(self):
        self.port.request.headers = {}
        self.assert_error(401, "invalid_webhook_secret", app.handle_webhook, "hotel")
        self.port.request.headers = {"X-Channex-Webhook-Secret": self.secret}
        self.port.request.content_length = 131073
        self.assert_error(413, "webhook_too_large", app.handle_webhook, "hotel")
        self.port.request.content_length = 100
        self.data["payload"]["property_id"] = REVISION
        self.assert_error(422, "invalid_channel_webhook", app.handle_webhook, "hotel")
        self.data["property_id"] = REVISION
        self.assert_error(422, "invalid_channel_webhook", app.handle_webhook, "hotel")
        self.assertIsNone(self.session.scalar(select(ChannelJob)))

    def test_suspended_hotel_and_inactive_connection_stop_processing(self):
        self.tenant.status = "suspended"
        self.assert_error(403, "tenant_suspended", app.handle_webhook, "hotel")
        self.connection.active = False
        self.assert_error(409, "channel_inactive", app.handle_webhook, "hotel")
        self.entitlements.assert_not_called()

    def test_unknown_events_are_ignored_and_credentials_never_serialized(self):
        self.data["event"] = "other"
        self.assertEqual(app.handle_webhook("hotel"), (dict(accepted=True, ignored=True), 202))
        body = app.connection_json(self.connection)
        self.assertTrue(body["webhookConfigured"])
        self.assertNotIn(self.secret, str(body))
        self.assertNotIn("private-key", str(body))
        self.assertIsNone(self.session.scalar(select(ChannelJob)))

    def test_incident_deduplication_redaction_assignment_resolution_and_reopening(self):
        self.data.update(
            event="rate_error",
            timestamp="2026-01-01T07:00:00+07:00",
            payload=dict(channel_event_id=REVISION, channel_name="Example", guest="private"),
        )
        body, status = app.handle_webhook("hotel")
        key = body["incidentId"]
        self.assertEqual((status, app.handle_webhook("hotel")[0]["incidentId"]), (202, key))
        self.incident_audit.assert_called_once()
        self.stub(incidents, "pagination", return_value=(1, 25))
        result = incidents.handle_incidents("hotel")
        self.assertEqual(result["assignees"], [dict(id="actor", name="Owner")])
        self.assertNotIn("private", str(result))
        self.assertEqual(result["items"][0]["details"]["timestamp"], "2026-01-01T00:00:00+00:00")
        self.assertEqual(incidents.handle_incidents("other")["items"], [])
        self.stub(
            incidents,
            "begin_write",
            side_effect=lambda *args, **kwargs: (self.data["action"], "f" * 64, None),
        )
        self.data = dict(action="assign", assigneeId="unknown", reason="Check")
        action = incidents.handle_incident_action
        self.assert_error(422, "invalid_assignee", action, "hotel", key)
        self.data["assigneeId"] = "actor"
        self.assertEqual(action("hotel", key)["assigneeId"], "actor")
        self.data = dict(action="resolve", reason="Verified")
        self.assert_error(422, "verification_required", action, "hotel", key)
        self.data["verified"] = True
        self.assertEqual(action("hotel", key)["resolvedBy"], "actor")
        self.assertEqual(incidents.handle_incidents("hotel")["items"], [])
        self.data = dict(action="reopen", reason="Recheck")
        self.assertIsNone(action("hotel", key)["resolvedAt"])
        self.assertEqual(len(self.session.scalars(select(ChannelActionReceipt)).all()), 3)

    def test_invalid_incident_metadata_never_persisted(self):
        self.data.update(event="sync_error", timestamp="2026-01-01T12:00:00")
        self.assert_error(422, "invalid_channel_webhook", app.handle_webhook, "hotel")
        self.data.update(timestamp=None, payload={"channel_id": "not-a-uuid"})
        self.assert_error(422, "invalid_channel_webhook", app.handle_webhook, "hotel")
        self.assertIsNone(self.session.scalar(select(ChannelSyncIncident)))

    def test_job_history_is_scoped_ordered_and_bound_to_query(self):
        jobs = [
            service.queue_job(
                "hotel", "actor", "pull_bookings", {"revisionId": str(i), "private": "hidden"}
            )
            for i in range(2)
        ]
        service.queue_job("other", "actor", "pull_bookings", {"revisionId": "other"})
        for i, job in enumerate(jobs):
            job.created_at = datetime(2025, 1, i + 1, tzinfo=UTC)
        self.port.request.args = MultiDict(
            dict(pageSize="1", kind="pull_bookings", status="queued")
        )
        first = history.handle_jobs("hotel")
        self.assertEqual(first["pagination"]["totalItems"], 2)
        self.assertEqual(first["items"][0]["id"], jobs[1].id)
        self.assertNotIn("hidden", str(first))
        self.port.request.args["cursor"] = first["pagination"]["nextCursor"]
        second = history.handle_jobs("hotel")
        self.assertEqual(second["items"][0]["id"], jobs[0].id)
        self.assert_error(422, "invalid_cursor", history.handle_jobs, "other")
        self.port.request.args["pageSize"] = "2"
        self.assert_error(422, "invalid_cursor", history.handle_jobs, "hotel")
        self.port.request.args.clear()
        self.assert_error(404, "not_found", history.handle_job_detail, "other", jobs[0].id)
        self.assertEqual(history.handle_job_detail("hotel", jobs[0].id)["revisionId"], "0")

    def test_retry_review_resets_attempts_without_duplicating_job(self):
        job = service.queue_job("hotel", "prior", "pull_bookings", {"revisionId": REVISION})
        job.status, job.error_code, job.attempts = "needs_review", "problem", 3
        self.data = {}
        self.assert_error(404, "not_found", app.handle_retry_job, "other", job.id)
        body, status = app.handle_retry_job("hotel", job.id)
        self.assertEqual(
            (status, body["status"], body["attempts"], body["errorCode"]), (202, "queued", 0, None)
        )
        self.assertEqual(job.payload, dict(revisionId=REVISION, retryReview=True))
        self.assertEqual(job.actor_id, "actor")
        self.assert_error(409, "channel_job_not_failed", app.handle_retry_job, "hotel", job.id)

    def test_reconciliation_requires_current_revision_and_empty_booking_queue(self):
        # SQLite lacks PostgreSQL DISTINCT ON for the load history. Keep the
        # pending/review counts real while supplying an empty load history.
        self.stub(
            onboarding,
            "db",
            new=Row(session=Row(scalars=lambda query: [], scalar=self.session.scalar)),
        )
        self.stub(service, "drain_pending_ari")
        publish = self.stub(workflow, "queue_reconciliation_ari")
        self.data = dict(confirm=True, revision="old")
        self.assert_error(
            409, "channel_onboarding_changed", app.handle_reconcile_inventory, "hotel"
        )
        self.data["revision"] = self.connection.inventory_revision
        job = service.queue_job("hotel", "actor", "ack_revision", {"revisionId": REVISION})
        self.assert_error(409, "channel_onboarding_busy", app.handle_reconcile_inventory, "hotel")
        publish.assert_not_called()
        job.status = "succeeded"
        result = app.handle_reconcile_inventory("hotel")
        self.assertIsNotNone(result["onboarding"]["reconciledAt"])
        publish.assert_called_once_with(self.connection)

    def test_manual_push_requires_reconciliation_and_bounded_window(self):
        self.data = dict(kind="push_ari", start="2026-01-01", end="2026-02-02")
        self.assert_error(409, "channel_inventory_unreconciled", app.handle_create_job, "hotel")
        self.connection.inventory_reconciled_at = datetime.now(UTC)
        self.assert_error(422, "channel_window_too_large", app.handle_create_job, "hotel")
        self.data["end"] = "2026-02-01"
        body, status = app.handle_create_job("hotel")
        self.assertEqual((status, body["start"], body["end"]), (202, "2026-01-01", "2026-02-01"))
        self.data = dict(kind="pull_bookings", start="2026-01-01")
        self.assert_error(422, "invalid_channel_job", app.handle_create_job, "hotel")

    def test_booking_import_request_invalidates_inventory_and_deduplicates(self):
        self.connection.inventory_reconciled_at = datetime.now(UTC)
        entity = dict(
            id=REVISION,
            attributes=dict(
                properties=[PROPERTY],
                is_active=True,
                channel="Example",
                actions=["load_future_reservations"],
                rate_plans=[dict(id="mapping", rate_plan_id="plan")],
            ),
        )
        self.stub(support, "verify_channel", return_value=entity)
        client = Mock()
        args = ("staging", client, dict(id=PROPERTY), entity)
        first = onboarding.request_existing_bookings(*args)
        self.assertIsNone(self.connection.inventory_reconciled_at)
        self.assertEqual(
            first[0]["job"]["id"], onboarding.request_existing_bookings(*args)[0]["job"]["id"]
        )
        self.assertEqual(first[0]["job"]["kind"], "load_bookings")
        target = onboarding.load_target(entity)
        entity["attributes"]["rate_plans"][0]["rate_plan_id"] = "changed"
        self.assert_error(
            409,
            "channel_onboarding_changed",
            onboarding.validate_load,
            client,
            self.connection,
            REVISION,
            target,
        )
        entity["attributes"]["actions"] = []
        self.assert_error(
            409,
            "channel_load_unsupported",
            onboarding.validate_load,
            client,
            self.connection,
            REVISION,
        )
