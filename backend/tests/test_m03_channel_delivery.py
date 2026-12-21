"""Provider and transaction boundaries are fakes. No external publication occurs."""

from datetime import UTC, datetime
from types import SimpleNamespace as Row
from unittest.mock import Mock, call
from uuid import UUID

from pms_api.channels import publication, service, workflow
from pms_api.channels.client import ProviderError
from tests.application_fixture import ApplicationCase


class PublicationTests(ApplicationCase):
    def setUp(self):
        super().setUp()
        self.session = self.stub(publication, "db").session
        self.stub(publication, "g", new=self.port.state)
        self.stub(publication, "lock_tenant")
        self.stub(publication, "set_context")
        self.authorize = self.stub(service, "authorize_actor")
        self.stub(service, "prepare_publication")
        self.connection = Row(
            environment="staging",
            property_id="hotel",
            actor_id="actor",
            active=True,
            inventory_revision="v1",
            inventory_reconciled_at=datetime.now(UTC),
            credential_ref="ref",
            secrets_ciphertext=None,
            verified_at=None,
        )
        self.job = Row(id="push", actor_id="actor", attempts=0, payload={}, status="queued")
        self.session.scalar.side_effect = [self.connection, self.connection, False]
        self.session.get.side_effect = [self.job, self.job, self.port.state.user]
        self.supply = [
            dict(room_type_id="room", property_id="hotel", date="2026-01-01", availability=3)
        ]
        self.rates = [
            dict(
                rate_plan_id="plan",
                property_id="hotel",
                date="2026-01-01",
                rate="50",
                stop_sell=False,
            )
        ]
        self.snapshot = self.stub(service, "ari_snapshot", return_value=(self.supply, self.rates))
        self.client = Mock()
        self.client.availability.return_value = {"room": {"2026-01-01": 0}}
        self.client.restrictions.return_value = {
            "plan": {"2026-01-01": {"rate": "50.00", "stop_sell": False}}
        }

    def publish(self):
        return publication.publish_ari("hotel", self.job, self.connection, self.client)

    def test_only_verified_reopen_creates_receipt_for_current_revision(self):
        job, _ = self.publish()
        self.assertEqual(
            self.client.push_availability.call_args_list,
            [call([dict(self.supply[0], availability=0)]), call(self.supply)],
        )
        self.assertEqual(self.authorize.call_args_list, [call("hotel", "actor")] * 2)
        self.assertEqual(
            job.payload["acceptedAri"],
            dict(
                digest=workflow.ari_digest(self.supply, self.rates),
                environment="staging",
                propertyId="hotel",
                revision="v1",
            ),
        )
        self.assertEqual(job.attempts, 1)

    def assert_stays_closed(self, code):
        with self.assertRaises(ProviderError) as caught:
            self.publish()
        self.assertEqual(caught.exception.code, code)
        self.assertTrue(caught.exception.retryable)
        self.client.push_availability.assert_called_once_with(
            [dict(self.supply[0], availability=0)]
        )
        self.assertNotIn("acceptedAri", self.job.payload)

    def test_booking_arriving_between_staging_and_reopen_keeps_inventory_closed(self):
        self.session.scalar.side_effect = [self.connection, self.connection, True]
        self.assert_stays_closed("channel_bookings_pending")

    def test_room_count_change_during_io_prevents_reopening_stale_supply(self):
        self.snapshot.side_effect = [
            (self.supply, self.rates),
            ([dict(self.supply[0], availability=2)], self.rates),
        ]
        self.assert_stays_closed("channel_snapshot_changed")

    def test_failed_rate_readback_blocks_reopening(self):
        self.client.restrictions.return_value["plan"]["2026-01-01"]["rate"] = "invalid"
        self.assert_stays_closed("channel_rate_unverified")

    def test_changed_target_blocks_all_writes(self):
        self.session.scalar.side_effect = [
            Row(**{**vars(self.connection), "inventory_revision": "v2"})
        ]
        with self.assertRaises(ProviderError) as error:
            self.publish()
        self.assertEqual(error.exception.code, "channel_configuration_changed")
        self.client.push_availability.assert_not_called()

    def test_recovery_requeues_only_retryable_interrupted_publications(self):
        jobs = [
            Row(kind=kind, attempts=n)
            for kind, n in [("push_ari", 1), ("push_ari", 5), ("load_bookings", 1)]
        ]
        self.session.scalars.return_value = jobs
        publication.recover_publications("hotel")
        self.assertEqual(
            [(j.status, j.completed_at is None) for j in jobs],
            [("queued", True), ("failed", False), ("failed", False)],
        )
        self.assertEqual(jobs[-1].error_code, "channel_load_interrupted")
        self.session.commit.assert_called_once()


class FeedTests(ApplicationCase):
    def setUp(self):
        super().setUp()
        self.session = self.stub(service, "db").session
        self.queue = self.stub(service, "queue_job")
        self.job = Row(
            id="feed", actor_id="actor", kind="pull_bookings", payload={"retryFailed": True}
        )
        self.connection = Row(property_id="property")
        self.client = Mock()
        self.ids = [str(UUID(int=i)) for i in range(1, 101)]
        self.client.feed.return_value = [
            dict(id=key, attributes={"property_id": "property"}) for key in self.ids
        ]

    def dispatch(self):
        return service._run_job("hotel", self.job, self.connection, self.client)

    def test_full_page_acks_committed_skips_reviews_and_schedules_next_page(self):
        self.session.scalar.side_effect = [Row(outcome="imported"), None, None, "review"] + [
            None,
            None,
        ] * 98
        self.dispatch()
        calls = self.queue.call_args_list
        self.assertEqual(len(calls), 100)
        self.assertEqual(
            calls[0],
            call(
                "hotel",
                "actor",
                "ack_revision",
                dict(revisionId=self.ids[0]),
                "ack:" + self.ids[0],
                retry_failed=True,
            ),
        )
        self.assertEqual(
            calls[1],
            call(
                "hotel",
                "actor",
                "pull_bookings",
                dict(revisionId=self.ids[2]),
                "revision:" + self.ids[2],
                retry_failed=True,
            ),
        )
        self.assertEqual(
            calls[-1],
            call(
                "hotel",
                "actor",
                "pull_bookings",
                dict(feedPage=2, feedRun="feed", retryFailed=True),
                "feed-page:feed:2",
            ),
        )

    def test_cross_property_revision_never_queued(self):
        self.client.feed.return_value[0]["attributes"]["property_id"] = "other"
        with self.assertRaises(ProviderError) as error:
            self.dispatch()
        self.assertEqual(error.exception.code, "provider_invalid_response")
        self.queue.assert_not_called()

    def test_ack_requires_commit_receipt(self):
        self.job.kind = "ack_revision"
        self.job.payload = dict(revisionId=self.ids[0])
        self.session.scalar.side_effect = [None, "receipt"]
        with self.assertRaises(ProviderError) as error:
            self.dispatch()
        self.assertEqual(error.exception.code, "channel_commit_required")
        self.client.ack.assert_not_called()
        self.dispatch()
        self.client.ack.assert_called_once_with(self.ids[0])

    def test_publication_ranges_merge_adjacent_nights_without_bridging_gaps(self):
        def span(start, end):
            return {"start": f"2026-01-{start:02}", "end": f"2026-01-{end:02}"}

        self.assertEqual(
            service.publication_ranges([span(3, 5), span(1, 3), span(7, 9), span(2, 4)]),
            [span(1, 5), span(7, 9)],
        )
        with self.assertRaises(ProviderError) as error:
            service.publication_ranges([span(2, 2)])
        self.assertEqual(error.exception.code, "channel_mapping_invalid")
