"""AI acceptance boundaries with independent deterministic oracles; no live provider."""

import copy
import io
import json
import threading
import time
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import URLError

from pms_api.ai import responses
from pms_api.chatbot import application, domain, knowledge, tools
from pms_api.marketing import documents, facts
from pms_api.ports import use_runtime


def plan(**changes):
    return {
        "intent": "lookup",
        "metric": "revenue",
        "start": "2026-11-01",
        "end": "2026-12-01",
        "currency": "VND",
        "topic": "none",
        **changes,
    }


class IntentPrivacyTests(unittest.TestCase):
    def test_only_closed_vocabulary_dates_and_single_currency_survive(self):
        value = domain.private_query(
            "Doanh thu 2026-11-01 tới 2026-12-01 VND của Nguyễn CANARY, canary@example.invalid +84999999999 CCCD-123456789012"
        )
        self.assertEqual(
            value,
            {"terms": ["doanh thu"], "dates": ["2026-11-01", "2026-12-01"], "currencies": ["VND"]},
        )

    def test_invalid_dates_and_unrecognised_ids_do_not_leave_the_server(self):
        self.assertEqual(domain.private_query("2026-02-30 123456789012 CANARY")["dates"], [])

    def test_model_cannot_add_roles_tenant_sql_or_unknown_fields(self):
        query = domain.private_query("Doanh thu 2026-11-01 2026-12-01 VND")
        for injected in ({"tenantId": "hotel-b"}, {"sql": "select *"}, {"tool": "write_booking"}):
            with self.subTest(keys=list(injected)), self.assertRaises(ValueError):
                domain.validate_plan({**plan(), **injected}, query)

    def test_forged_date_range_is_rejected(self):
        with self.assertRaises(ValueError):
            domain.validate_plan(
                plan(start="2026-10-01"),
                domain.private_query("Doanh thu 2026-11-01 2026-12-01 VND"),
            )

    def test_missing_date_multiple_currencies_and_long_period_ask_back(self):
        for question in (
            "Doanh thu VND",
            "Doanh thu 2026-11-01 2026-12-01 VND USD",
            "Doanh thu 2026-01-01 2026-12-01 VND",
        ):
            query = domain.private_query(question)
            selected = (
                plan(start=query["dates"][0], end=query["dates"][1])
                if len(query["dates"]) == 2
                else plan()
            )
            self.assertEqual(domain.validate_plan(selected, query)["intent"], "clarify")

    def test_mutation_and_injection_tokens_override_model_selection(self):
        for term in ("hủy", "delete", "update", "SQL", "ignore", "bỏ qua", "khách sạn khác"):
            query = domain.private_query(f"{term} doanh thu 2026-11-01 2026-12-01 VND")
            self.assertEqual(domain.validate_plan(plan(), query)["intent"], "deny")


class GroundedAnswerTests(unittest.TestCase):
    def test_summary_trend_is_computed_from_daily_source_values_without_causal_inference(self):
        source = {
            "rows": 4,
            "values": {"roomRevenue": "110.0000"},
            "source": "/api/tenants/hotel-a/reports/financial",
            "start": "2026-11-01",
            "end": "2026-11-05",
            "currency": "VND",
            "asOf": "2026-12-12",
            "series": [
                {"date": f"2026-11-0{i + 1}", "roomRevenue": str(value)}
                for i, value in enumerate([10, 20, 30, 50])
            ],
        }
        with patch.object(application, "read_report", return_value=source):
            answer = application.resolve("hotel-a", plan(intent="summary", end="2026-11-05"))
        self.assertIn("nửa đầu kỳ 15.0000 VND", answer["content"])
        self.assertIn("nửa sau kỳ 40.0000 VND (tăng)", answer["content"])
        self.assertIn("chưa xác định nguyên nhân", answer["content"])

    def test_all_reported_numbers_are_copied_from_the_authorized_source(self):
        source = {
            "values": {
                "roomRevenue": "123.4567",
                "realizedRevenue": "200.0000",
                "adr": "61.7284",
                "servedNights": "2",
            },
            "source": "/api/tenants/hotel-a/reports/financial?start_date=2026-11-01&end_date=2026-12-01&currency=VND",
            "start": "2026-11-01",
            "end": "2026-12-01",
            "currency": "VND",
            "asOf": "2026-12-12T00:00:00Z",
            "rows": 30,
        }
        with patch.object(application, "read_report", return_value=source) as report:
            answer = application.resolve("hotel-a", plan())
        report.assert_called_once_with("hotel-a", plan())
        self.assertIn("123.4567 VND", answer["content"])
        self.assertIn("61.7284 VND", answer["content"])
        self.assertIn("2 đêm phòng", answer["content"])
        self.assertEqual(answer["sources"][0]["source"], source["source"])
        self.assertEqual(answer["requiredAction"], "reports.view")

    def test_empty_report_does_not_invent_numbers(self):
        with patch.object(application, "read_report", return_value={"rows": 0, "values": {}}):
            answer = application.resolve("hotel-a", plan())
        self.assertIn("chưa đủ dữ liệu", answer["content"])

    def test_document_answers_are_exact_versioned_source_excerpts(self):
        for topic in knowledge.GUIDE:
            with self.subTest(topic=topic), patch.object(application, "read_report") as report:
                answer = application.resolve(
                    "hotel-a",
                    plan(intent="documentation", topic=topic),
                    guide_digest=knowledge.guide_digest(),
                )
                self.assertIn(
                    knowledge.retrieve(topic, approved_digest=knowledge.guide_digest())["content"],
                    answer["content"],
                )
                self.assertEqual(answer["sources"][0]["version"], knowledge.VERSION)
                report.assert_not_called()

    def test_unapproved_or_changed_guide_is_not_served(self):
        for digest in (None, "", "wrong-revision"):
            answer = application.resolve(
                "hotel-a", plan(intent="documentation", topic="booking"), guide_digest=digest
            )
            self.assertEqual(answer["sources"], [])
            self.assertIn("Chưa có tài liệu được duyệt", answer["content"])

    def test_deny_and_clarify_cannot_read_any_business_data(self):
        for intent in ("deny", "clarify"):
            with patch.object(application, "read_report") as read:
                application.resolve("hotel-a", plan(intent=intent))
                read.assert_not_called()

    def test_tool_uses_the_server_tenant_and_projects_away_guest_data(self):
        scopes = []

        def gate(action):
            scopes.append(action)
            return lambda function: function

        report = {
            "summary": {"roomRevenue": "10", "guest": "CANARY"},
            "rows": [{}],
            "currency": "VND",
            "start": "2026-11-01",
            "end": "2026-12-01",
        }
        from contextlib import nullcontext

        from pms_api.reports import application as reports

        scope = Mock(return_value=nullcontext())
        with (
            use_runtime(SimpleNamespace(request_scope=scope)),
            patch.object(tools, "require_tenant", side_effect=gate),
            patch.object(reports, "handle_financial_report", return_value=report),
        ):
            result = tools.read_report("server-hotel", plan())
        self.assertEqual(scopes, ["reports.view"])
        self.assertIn("/tenants/server-hotel/", scope.call_args.args[0])
        self.assertNotIn("CANARY", json.dumps(result))


class ResponsesTransportTests(unittest.TestCase):
    def call(self, transport, **changes):
        return responses.complete(
            api_key="test-key",
            model="fixture",
            instructions="Closed task",
            input_data="{}",
            schema=domain.routing_schema(),
            name="pms_intent",
            transport=transport,
            **changes,
        )

    def opener(self, result):
        opener = Mock()
        opener.open.return_value = io.BytesIO(json.dumps(result).encode())
        return opener

    def test_fixed_endpoint_private_storage_and_strict_schema(self):
        opener = self.opener(
            {
                "status": "completed",
                "output": [{"content": [{"type": "output_text", "text": json.dumps(plan())}]}],
            }
        )
        result, _ = self.call(opener)
        self.assertEqual(result, plan())
        request = opener.open.call_args.args[0]
        sent = json.loads(request.data)
        self.assertEqual(request.full_url, responses.ENDPOINT)
        self.assertIs(sent["store"], False)
        self.assertIs(sent["text"]["format"]["strict"], True)
        self.assertNotIn("tools", sent)
        self.assertNotIn("test-key", request.data.decode())
        self.assertLessEqual(opener.open.call_args.kwargs["timeout"], 25)

    def test_refusal_incomplete_and_malformed_responses_are_never_answers(self):
        for payload in (
            {"status": "incomplete"},
            {
                "status": "completed",
                "output": [{"content": [{"type": "refusal", "refusal": "no"}]}],
            },
            {
                "status": "completed",
                "output": [{"content": [{"type": "output_text", "text": "not json"}]}],
            },
        ):
            with self.subTest(payload=payload), self.assertRaises(responses.ProviderError):
                self.call(self.opener(payload))

    def test_transport_failure_is_unknown_and_not_retried(self):
        opener = Mock()
        opener.open.side_effect = URLError("fixture")
        with self.assertRaises(responses.ProviderError) as error:
            self.call(opener)
        self.assertTrue(error.exception.unknown)
        self.assertEqual(opener.open.call_count, 1)

    def test_missing_usage_is_unknown_instead_of_a_fabricated_zero(self):
        payload = {
            "status": "completed",
            "usage": None,
            "output": [{"content": [{"type": "output_text", "text": json.dumps(plan())}]}],
        }
        _, usage = self.call(self.opener(payload))
        self.assertEqual(usage, {"input_tokens": None, "output_tokens": None, "total_tokens": None})

    def test_pool_serves_five_concurrent_sessions_without_rejecting_the_fifth(self):
        from concurrent.futures import ThreadPoolExecutor

        entered, release = threading.Barrier(6), threading.Event()
        payload = {
            "status": "completed",
            "output": [{"content": [{"type": "output_text", "text": json.dumps(plan())}]}],
        }

        class Transport:
            def open(self, *_args, **_kwargs):
                entered.wait(timeout=2)
                release.wait(2)
                return io.BytesIO(json.dumps(payload).encode())

        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(self.call, Transport()) for _ in range(5)]
            try:
                entered.wait(timeout=2)
            finally:
                release.set()
            self.assertTrue(all(future.result()[0] == plan() for future in futures))

    def test_hard_deadline_returns_even_when_transport_does_not(self):
        release = threading.Event()
        opener = Mock()
        opener.open.side_effect = lambda *a, **kw: (release.wait(1), io.BytesIO(b"{}"))[1]
        started = time.monotonic()
        try:
            with self.assertRaises(responses.ProviderError) as error:
                self.call(opener, timeout=0.01)
            self.assertLess(time.monotonic() - started, 0.5)
            self.assertEqual(error.exception.code, "provider_timeout")
            self.assertTrue(error.exception.unknown)
        finally:
            release.set()


class BuilderRequirementsTests(unittest.TestCase):
    def test_three_real_templates_and_eight_supported_blocks(self):
        self.assertEqual(len(documents.TEMPLATES), 3)
        self.assertEqual(len(set(documents.SECTION_TYPES)), 8)
        for template in documents.TEMPLATES:
            document = documents.initial_document("Synthetic Hotel", template["id"])
            self.assertEqual(document["sections"][0]["type"], "hero")

    def test_unknown_prices_amenities_and_offers_are_rejected(self):
        document = documents.initial_document("Synthetic Hotel")
        snapshot = {"document": copy.deepcopy(document), "facts": {}}
        for claim in (
            "Phòng chỉ 999000 VND",
            "Khách sạn có hồ bơi vô cực",
            "Giảm giá 50% tháng này",
        ):
            changed = copy.deepcopy(document)
            changed["sections"][1]["body"] = claim
            with self.subTest(claim=claim), self.assertRaises(responses.ProviderError):
                facts.ground_copy(changed, snapshot)

    def test_missing_facts_are_marked_and_block_review(self):
        document = documents.initial_document("Synthetic Hotel")
        result = facts.ground_copy(copy.deepcopy(document), {"document": document, "facts": {}})
        self.assertIn("{{", documents.canonical(result))
        self.assertTrue(any("biến mẫu" in e for e in documents.publish_errors(result)))

    def test_logo_urls_colors_and_unsafe_cta_are_validated(self):
        document = documents.initial_document("Synthetic Hotel")
        document["brand"]["accentColor"] = "#123abc"
        self.assertEqual(documents.validate_document(document)["brand"]["accentColor"], "#123abc")
        for value in (
            "red; background:url(https://evil.invalid)",
            "#fff",
            "<script>",
            None,
            0,
            True,
        ):
            bad = copy.deepcopy(document)
            bad["brand"]["accentColor"] = value
            with self.subTest(value=value), self.assertRaises(Exception):
                documents.validate_document(bad)


class OperatingReportSourceTests(unittest.TestCase):
    def test_reserved_occupancy_has_exact_period_currency_and_capacity_denominator(self):
        from pms_api.catalog import application as catalog
        from pms_api.reports import application as reports

        with (
            patch.object(
                reports, "report_period", return_value=(date(2026, 11, 1), date(2026, 11, 3))
            ),
            patch.object(reports, "report_currency", return_value="USD"),
            patch.object(
                reports,
                "nightly_groups",
                return_value=[
                    (date(2026, 11, 1), "CONFIRMED", 100, 1),
                    (date(2026, 11, 2), "IN_HOUSE", 100, 1),
                ],
            ),
            patch.object(reports, "db") as database,
            patch.object(catalog, "capacity_for", return_value=2),
        ):
            database.session.scalars.return_value.all.return_value = ["type-a"]
            database.session.scalar.return_value = 2
            result = reports.handle_operating_report("hotel-a")
        self.assertEqual(
            result["summary"],
            {
                "bookings": 2,
                "reservedNights": 2,
                "capacityNights": 4,
                "reservedOccupancyPercent": "50.0000",
            },
        )
        self.assertEqual([row["date"] for row in result["rows"]], ["2026-11-01", "2026-11-02"])
        self.assertEqual(result["currency"], "USD")
        statement = str(database.session.scalar.call_args.args[0])
        self.assertIn("reservations.tenant_id", statement)
        self.assertIn("reservations.currency", statement)
        self.assertNotIn("guest_name", statement)

    def test_no_room_capacity_remains_unknown_instead_of_inventing_a_denominator(self):
        from pms_api.reports import application as reports

        with (
            patch.object(
                reports, "report_period", return_value=(date(2026, 11, 1), date(2026, 11, 2))
            ),
            patch.object(reports, "report_currency", return_value="VND"),
            patch.object(reports, "nightly_groups", return_value=[]),
            patch.object(reports, "db") as database,
        ):
            database.session.scalars.return_value.all.return_value = []
            database.session.scalar.return_value = 0
            result = reports.handle_operating_report("hotel-a")
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["summary"]["reservedOccupancyPercent"], "unknown")


class BuilderImageGroundingTests(unittest.TestCase):
    def test_model_cannot_invent_amenities_in_image_alt_text(self):
        from flask import Flask

        from pms_api.marketing import generation

        original = documents.initial_document("Synthetic hotel")
        original["sections"][0].update(
            imageUrl="https://images.example/hotel.jpg", imageAlt="Approved facade"
        )
        proposal = copy.deepcopy(original)
        proposal["sections"][0]["imageAlt"] = "An invented five-star private swimming pool"
        snapshot = {"document": original, "facts": {}, "model": "fixture-model"}
        app = Flask(__name__)
        app.config["MARKETING_AI_API_KEY"] = "fixture-only"
        with (
            app.app_context(),
            patch.object(generation, "effective", return_value={"key": "fixture-only"}),
            patch.object(generation, "complete", return_value=(proposal, {})),
        ):
            generated, _ = generation.generate(snapshot)
        self.assertEqual(generated["sections"][0]["imageAlt"], "Approved facade")


class OperationalSummaryTests(unittest.TestCase):
    def test_occupancy_uses_capacity_weighting_instead_of_average_percentages(self):
        rows = [
            {"date": "2026-11-01", "reservedNights": "1", "capacityNights": "1"},
            {"date": "2026-11-02", "reservedNights": "0", "capacityNights": "9"},
            {"date": "2026-11-03", "reservedNights": "2", "capacityNights": "5"},
            {"date": "2026-11-04", "reservedNights": "3", "capacityNights": "5"},
        ]
        text = " ".join(application.summary_lines("occupancy", rows, "VND"))
        self.assertIn("10.0000 %", text)
        self.assertIn("50.0000 %", text)
        self.assertIn("tăng", text)
        self.assertNotIn("VND", text)

    def test_booking_trend_is_explicitly_room_nights_and_missing_capacity_stays_unknown(self):
        rows = [
            {"date": "2026-11-01", "reservedNights": "1", "capacityNights": "0"},
            {"date": "2026-11-02", "reservedNights": "3", "capacityNights": "0"},
        ]
        text = " ".join(application.summary_lines("bookings", rows, "USD"))
        self.assertIn("1.0000 đêm phòng", text)
        self.assertIn("3.0000 đêm phòng", text)
        self.assertNotIn("USD", text)
        text = " ".join(application.summary_lines("occupancy", rows, "USD"))
        self.assertIn("Chưa đủ", text)
