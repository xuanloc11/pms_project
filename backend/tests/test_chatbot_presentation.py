"""Locale output, exact money and context-slot regression checks without a provider."""

import unittest
from datetime import UTC, date, datetime
from unittest.mock import patch

from pms_api.chatbot import application, calendar, domain, planner
from pms_api.chatbot.presentation import number, presentation
from tests.test_chatbot_context import plan, report
from tests.test_chatbot_planner import document, task


class PresentationTests(unittest.TestCase):
    def test_operational_counts_use_localized_status_names(self):
        selected = {
            "intent": "lookup",
            "tasks": [
                task(
                    tool="housekeeping.tasks",
                    metric="housekeeping",
                    start="2026-12-23",
                    end="2026-12-24",
                    filter="pending",
                )
            ],
        }
        result = {
            "count": 22,
            "counts": {"pending": 22},
            "label": "nhiệm vụ buồng phòng",
            "source": "/api/tenants/hotel-a/workspace",
            "asOf": "2026-12-22",
        }
        for locale, expected in (("vi", "Chờ xử lý"), ("en-US", "Pending"), ("zh-CN", "待处理")):
            with patch.object(application, "read_operational", return_value=result):
                answer = application.resolve("hotel-a", selected, locale=locale)
            self.assertIn(expected, answer["content"])
            self.assertIn("22", answer["content"])
            self.assertEqual(answer["verification"]["status"], "verified")

    def test_verified_comparison_uses_ui_language_without_changing_currency_or_numbers(self):
        selected = plan(intent="compare", comparison=["2026-11-01", "2026-12-01"])
        for locale, difference, heading in (
            ("vi", "-45.790.000 VND", "Kỳ gốc"),
            ("en-US", "-45,790,000 VND", "Base period"),
            ("zh-CN", "-45,790,000 VND", "基准期间"),
        ):
            with self.subTest(locale=locale):
                answer = application.resolve(
                    "hotel-a",
                    selected,
                    locale=locale,
                    report_reader=lambda _tenant, item: report(
                        item,
                        "121767500.0000" if item["start"] == "2026-12-01" else "167557500.0000",
                    ),
                )
                self.assertIn(difference, answer["content"])
                self.assertIn(heading, answer["content"])
                self.assertEqual(answer["verification"]["status"], "verified")
                self.assertTrue(all(source["currency"] == "VND" for source in answer["sources"]))
                if locale != "vi":
                    self.assertNotIn("Doanh thu", answer["content"])
                    self.assertNotIn("Kỳ gốc", answer["content"])

    def test_decimal_format_is_exact_and_locale_never_leaks_between_requests(self):
        with presentation("en-US"):
            self.assertEqual(number("123456789012345.6789"), "123,456,789,012,345.6789")
        self.assertEqual(number("123456789012345.6789"), "123.456.789.012.345,6789")

    def test_month_confirmation_suggestions_can_be_submitted_in_all_ui_languages(self):
        selected = {
            "intent": "clarify",
            "missingParameters": ["periodYear"],
            "proposedPeriod": {"month": 12, "year": 2026},
        }
        for locale in ("vi", "en-US", "zh-CN"):
            answer = application.resolve("hotel-a", selected, locale=locale)
            result = calendar.month_slot(
                domain.normalized(answer["suggestedQuestions"][0]), date(2026, 12, 21)
            )
            self.assertTrue(result["confirmed"])
            self.assertEqual(result["dates"], ["2026-12-01", "2027-01-01"])

    def test_missing_slot_fallback_and_extended_hotel_currency_follow_request_settings(self):
        for locale, expected in (("en-US", "date range"), ("zh-CN", "日期范围")):
            result = planner.interpret(
                document(task()),
                {
                    "messages": [{"role": "user", "content": "Tiền phòng bao nhiêu?"}],
                    "locale": locale,
                },
                {"currency": "CHF"},
            )
            self.assertEqual(result["missingParameters"], ["period"])
            self.assertIn(expected, result["content"])
            self.assertEqual(result["conversationState"]["tasks"][0]["currency"], "CHF")
        self.assertEqual(domain.private_query("Đổi sang CHF và HKD")["currencies"], ["CHF", "HKD"])

    def test_comparison_followup_can_verify_relative_period_using_only_server_memory(self):
        first = task(start="2026-12-01", end="2027-01-01", currency="VND")
        second = task(start="2026-11-01", end="2026-12-01", currency="VND")
        result = planner.interpret(
            document(first, second, intent="compare"),
            {
                "messages": [{"role": "user", "content": "Compare with last month"}],
                "locale": "en-US",
            },
            {"currency": "VND"},
            planner.state([first]),
            now=datetime(2026, 12, 21, tzinfo=UTC),
        )
        self.assertEqual(result["intent"], "compare")
        self.assertTrue(all(row["periodConfirmed"] for row in result["tasks"]))

    def test_calendar_fills_pending_period_and_avoids_reasking_a_known_goal(self):
        first = task(currency="VND")
        memory = planner.state([first], ["period"])
        value = document(task(start="2026-12-01", end="2026-12-31"), intent="clarify")
        result = planner.interpret(
            value,
            {"messages": [{"role": "user", "content": "Tháng này"}], "locale": "vi"},
            {"currency": "VND"},
            memory,
            now=datetime(2026, 12, 22, tzinfo=UTC),
        )
        self.assertEqual(result["intent"], "lookup")
        self.assertEqual(result["tasks"][0]["end"], "2027-01-01")

    def test_reference_comparison_keeps_saved_baseline_when_model_reverses_the_periods(self):
        first = task(start="2026-12-01", end="2027-01-01", currency="VND")
        second = task(start="2026-11-01", end="2026-12-01", currency="VND")
        result = planner.interpret(
            document(second, first, intent="compare"),
            {"messages": [{"role": "user", "content": "So sánh với tháng trước"}], "locale": "vi"},
            {"currency": "VND"},
            planner.state([first]),
            now=datetime(2026, 12, 22, tzinfo=UTC),
        )
        self.assertEqual(result["intent"], "compare")
        self.assertEqual(result["tasks"][0]["start"], "2026-12-01")
        self.assertEqual(result["tasks"][1]["start"], "2026-11-01")


if __name__ == "__main__":
    unittest.main()
