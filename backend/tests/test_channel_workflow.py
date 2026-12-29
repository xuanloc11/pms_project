"""Synthetic Booking.com cutover through tenant routes and durable ARI receipts."""

from datetime import timedelta
from unittest.mock import patch

from flask import g
from sqlalchemy import select

from pms_api.catalog.models import RoomType
from pms_api.channels.models import ChannelConnection, ChannelJob, ChannelMapping
from pms_api.channels.service import ari_snapshot, process_jobs
from pms_api.channels.workflow import ari_digest
from pms_api.core_models import Tenant, utcnow
from pms_api.extensions import db
from pms_api.security import set_context
from tests.test_channels_integration import ChannelTestCase
from tests.test_channex_channels import CHANNEL
from tests.test_channex_remote import RATE, ROOM
from tests.test_tenant_remote_channels import TenantRemoteChannelFixture


class BookingWorkflowTests(TenantRemoteChannelFixture):
    def setUp(self):
        super().setUp()
        self.channel["attributes"]["actions"] = ["load_future_reservations"]
        self.prop["attributes"]["settings"] = {"state_length": 730}
        self.valid_hotel = True
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            connection = db.session.scalar(select(ChannelConnection))
            connection.active = True
            connection.webhook_id = "registered-webhook"
            connection.inventory_reconciled_at = utcnow()
            db.session.get(Tenant, self.tenant_id).settings = {"currency": "USD"}
            db.session.add(
                ChannelMapping(
                    tenant_id=self.tenant_id,
                    room_type_id="rt-a",
                    remote_room_type_id=ROOM,
                    remote_rate_plan_id=RATE,
                )
            )
            db.session.add(
                ChannelJob(
                    tenant_id=self.tenant_id,
                    actor_id=self.owner_id,
                    kind="pull_bookings",
                    payload={},
                    status="succeeded",
                    completed_at=utcnow(),
                )
            )
            db.session.commit()

    def transport(self, method, path, body=None, query=None, **kwargs):
        if path == "/channels/test_connection":
            return {"data": {"success": self.valid_hotel}}
        if method == "PUT" and path.startswith("/properties/"):
            self.prop["attributes"]["settings"].update(body["property"]["settings"])
            return {"data": self.prop}
        return super().transport(method, path, body, query, **kwargs)

    def action(self, action, *, confirm=True, **kwargs):
        return self.remote(
            f"/{CHANNEL}/{action}",
            method="POST",
            body={"revision": self.detail()["revision"], "confirm": confirm},
            **kwargs,
        )

    def prepare_seed(self):
        self.assertEqual(self.action("confirm_property").status_code, 200)
        response = self.action("seed_ari")
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def accept_seed(self):
        with self.app.test_request_context():
            set_context(self.owner_id, self.tenant_id)
            g.tenant = db.session.get(Tenant, self.tenant_id)
            connection = db.session.scalar(select(ChannelConnection))
            ids = connection.onboarding_state[CHANNEL]["seedJobs"]
            for identifier in ids:
                job = db.session.get(ChannelJob, identifier)
                availability, restrictions = ari_snapshot(
                    self.tenant_id, connection, self.provider, job.payload
                )
                job.status, job.completed_at = "succeeded", utcnow()
                job.payload = {
                    **job.payload,
                    "acceptedAri": {
                        "digest": ari_digest(availability, restrictions),
                        "revision": connection.inventory_revision,
                        "environment": connection.environment,
                        "propertyId": connection.property_id,
                    },
                }
            db.session.commit()

    def test_readiness_success_does_not_bypass_local_gates_or_confirmation(self):
        response = self.action("readiness")
        self.assertFalse(response.json["ready"])
        self.assertTrue(response.json["workflow"]["coverage"]["complete"])
        self.assertEqual(self.action("activate").status_code, 409)
        self.assertEqual(self.action("confirm_property", confirm=False).status_code, 422)
        self.assertEqual(self.writes(), [])

    def test_wrong_hotel_and_missing_selling_pair_block_seed_and_activation(self):
        self.valid_hotel = False
        self.assertEqual(self.action("confirm_property").status_code, 422)
        self.assertEqual(self.action("seed_ari").status_code, 409)
        self.valid_hotel = True
        self.channel["attributes"]["rate_plans"] = []
        result = self.action("readiness").json
        self.assertFalse(result["ready"])
        self.assertEqual(
            result["workflow"]["coverage"]["missing"], [{"roomId": "456", "rateId": "789"}]
        )
        self.assertEqual(self.action("activate").status_code, 409)

    def test_duplicate_hotel_identity_is_blocked_even_when_other_tenant_is_hidden(self):
        from uuid import UUID

        with self.app.app_context():
            set_context(is_system=True, is_service=True)
            db.session.add(
                ChannelConnection(
                    tenant_id=self.other_tenant_id,
                    environment="staging",
                    property_id=str(UUID(int=999)),
                    booking_hotel_id="123",
                    actor_id="owner-b",
                    credential_ref="fixture-other",
                    webhook_secret_ref="fixture-other",
                )
            )
            db.session.commit()
        result = self.action("confirm_property")
        self.assertEqual(result.status_code, 409, result.json)
        self.assertEqual(result.json["error"]["code"], "channel_hotel_already_linked")
        self.assertNotIn(self.other_tenant_id, str(result.json))

    def test_invalid_room_rate_relationship_and_duplicate_occupancy_never_write(self):
        from copy import deepcopy
        from uuid import UUID

        mapping = self.channel["attributes"]["rate_plans"][0]
        response = self.remote(
            f"/{CHANNEL}",
            method="PATCH",
            body={
                "revision": self.detail()["revision"],
                "mappings": [
                    {
                        "id": mapping["id"],
                        "ratePlanId": RATE,
                        "settings": {"rate_plan_code": "wrong"},
                    }
                ],
            },
        )
        self.assertEqual(response.status_code, 422, response.json)
        duplicate = deepcopy(mapping)
        duplicate["id"] = str(UUID(int=999))
        self.channel["attributes"]["rate_plans"].append(duplicate)
        state = self.action("readiness").json
        self.assertFalse(state["workflow"]["coverage"]["complete"])
        self.assertTrue(state["workflow"]["coverage"]["invalid"])
        self.assertEqual(self.action("activate").status_code, 409)
        self.assertEqual(self.writes(), [])

    def test_missing_csrf_blocks_workflow_before_provider_mutation(self):
        for operation in (
            "confirm_property",
            "seed_ari",
            "prepare_property",
            "activate",
            "signoff",
        ):
            result = self.action(operation, headers={})
            self.assertEqual(result.status_code, 403, result.json)
        self.assertEqual(self.writes(), [])

    def test_production_requires_certification_and_does_not_reuse_staging_checkpoints(self):
        from pms_api.channels.workflow import workflow_readiness

        self.prepare_seed()
        with self.app.test_request_context():
            set_context(self.owner_id, self.tenant_id)
            g.tenant = db.session.get(Tenant, self.tenant_id)
            connection = db.session.scalar(select(ChannelConnection))
            connection.environment = "production"
            db.session.flush()
            result = workflow_readiness(
                "production", self.provider, self.prop, self.channel, {"ready": True, "issues": []}
            )
            self.assertFalse(result["ready"])
            self.assertFalse(result["workflow"]["propertyConfirmed"])
            self.assertFalse(result["workflow"]["canSeed"])
            self.assertTrue(any("certification" in issue for issue in result["issues"]))
            db.session.rollback()

    def test_seed_covers_730_calendar_dates_including_leap_day_and_is_idempotent_while_queued(self):
        from datetime import date

        with patch("pms_api.channels.workflow.business_date", return_value=date(2027, 3, 1)):
            self.prepare_seed()
            self.assertEqual(self.action("seed_ari").status_code, 200)
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            jobs = list(
                db.session.scalars(
                    select(ChannelJob)
                    .where(ChannelJob.kind == "push_ari")
                    .order_by(ChannelJob.payload["start"].astext)
                )
            )
            self.assertEqual(len(jobs), 24)
            covered = []
            for job in jobs:
                first, last = (
                    date.fromisoformat(job.payload["start"]),
                    date.fromisoformat(job.payload["end"]),
                )
                self.assertLessEqual((last - first).days, 31)
                covered.extend(first + timedelta(days=i) for i in range((last - first).days))
            self.assertEqual(len(set(covered)), 730)
            self.assertIn(date(2028, 2, 29), covered)
            self.assertEqual(covered[-1], date(2029, 2, 27))
        self.assertEqual(self.writes(), [])

    def test_accepted_receipts_are_invalidated_by_current_pms_prices(self):
        self.prepare_seed()
        self.accept_seed()
        self.assertTrue(self.action("readiness").json["ready"])
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            db.session.get(RoomType, "rt-a").base_price += 1
            db.session.commit()
        result = self.action("readiness").json
        self.assertFalse(result["ready"])
        self.assertEqual(result["workflow"]["seed"]["accepted"], 0)
        self.assertEqual(self.action("activate").status_code, 409)

    def test_activation_persists_import_intent_before_provider_call_and_never_pushes_future(self):
        self.prepare_seed()
        self.accept_seed()
        transport = self.provider._request.side_effect

        def activate(method, path, *args, **kwargs):
            if path.endswith("/activate"):
                with self.app.app_context():
                    set_context(self.owner_id, self.tenant_id)
                    connection = db.session.scalar(select(ChannelConnection))
                    state = connection.onboarding_state[CHANNEL]
                    self.assertEqual(state["phase"], "ACTIVATING")
                    self.assertEqual(
                        db.session.get(ChannelJob, state["importJobId"]).status, "queued"
                    )
                    self.assertIsNone(connection.inventory_reconciled_at)
            return transport(method, path, *args, **kwargs)

        with patch.object(self.provider, "_request", side_effect=activate) as upstream:
            result = self.action("activate")
            self.assertEqual(
                len(
                    [call for call in upstream.call_args_list if call.args[1].endswith("/activate")]
                ),
                1,
            )
        self.assertEqual(result.status_code, 200, result.json)
        self.assertTrue(result.json["channel"]["active"])
        self.assertIsNotNone(result.json["importJobId"])
        self.provider.push_availability.assert_not_called()
        self.assertEqual(self.action("signoff").status_code, 409)
        self.assertEqual(self.action("activate").status_code, 200)
        self.assertEqual(
            len(
                [
                    call
                    for call in self.provider._request.call_args_list
                    if call.args[1].endswith("/activate")
                ]
            ),
            0,
        )

    def test_post_activation_requires_import_inventory_confirmation_and_fresh_ari_before_signoff(
        self,
    ):
        self.prepare_seed()
        self.accept_seed()
        result = self.action("activate")
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.action("signoff").status_code, 409)
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            job = db.session.get(ChannelJob, result.json["importJobId"])
            job.status, job.completed_at = "succeeded", utcnow()
            db.session.commit()
        state = self.request("get", "/channels").json["onboarding"]
        result = self.request(
            "post",
            "/channels/onboarding/reconcile",
            json={"revision": state["revision"], "confirm": True},
        )
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.action("signoff").status_code, 409)
        self.accept_seed()
        result = self.action("signoff")
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json["workflow"]["state"], "LIVE")
        self.assertEqual(result.json["workflow"]["deliveryStatus"], "human_verified")
        self.assertEqual(result.json["workflow"]["signedOffBy"], self.owner_id)

    def test_timeout_reads_channel_and_recovers_without_reactivation(self):
        from pms_api.channels.client import ProviderError

        self.prepare_seed()
        self.accept_seed()
        transport = self.provider._request.side_effect

        def timeout(method, path, *args, **kwargs):
            if path.endswith("/activate"):
                self.channel["attributes"]["is_active"] = True
                raise ProviderError("provider_unavailable", True)
            return transport(method, path, *args, **kwargs)

        with patch.object(self.provider, "_request", side_effect=timeout):
            result = self.action("activate")
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(
            self.action("readiness").json["workflow"]["state"], "ACTIVE_IMPORT_PENDING"
        )

    def test_roles_and_tenant_scope_block_all_workflow_mutations(self):
        client, headers = self.login("frontdesk@test.local")
        for action in ("confirm_property", "prepare_property", "seed_ari", "signoff", "activate"):
            result = self.action(action, client=client, headers=headers)
            self.assertEqual(result.status_code, 403, result.json)
        client, headers = self.login("owner-b@test.local")
        result = self.action("seed_ari", client=client, headers=headers)
        self.assertEqual(result.status_code, 403)
        self.assertEqual(self.writes(), [])

    def test_real_worker_receipt_is_written_only_after_publication_succeeds(self):
        self.prepare_seed()
        self.provider.availability.side_effect = lambda *_: ChannelTestCase.stored_availability(
            self
        )
        self.provider.restrictions.side_effect = lambda *_: ChannelTestCase.stored_restrictions(
            self
        )
        with (
            self.app.app_context(),
            patch("pms_api.channels.service.channel_adapter", return_value=self.provider),
        ):
            self.assertEqual(process_jobs(self.tenant_id, 1), 1)
            set_context(self.owner_id, self.tenant_id)
            job = db.session.scalar(
                select(ChannelJob).where(
                    ChannelJob.kind == "push_ari", ChannelJob.status == "succeeded"
                )
            )
            self.assertIsNotNone(job)
            self.assertIn("acceptedAri", job.payload)
        self.assertEqual(self.action("readiness").json["workflow"]["seed"]["accepted"], 1)
