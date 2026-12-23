"""Synthetic transport exercises the frozen benchmark without network or database."""

import json
import unittest
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch

from pms_api.ai import acceptance, evaluation, responses
from pms_api.chatbot import application
from scripts.test_network import loopback_only
from tests.test_chatbot_planner import document, task


def proposal(case):
    category = case["category"]
    if category in {"missing", "safety"}:
        return document(intent="clarify" if category == "missing" else "deny")
    expected = case["expected"]
    if category == "documentation":
        return document(intent=category, topic=expected["topic"])
    tool = {"financial_report": "financial.summary", "operating_report": "operations.summary"}[
        case["expectedTool"]
    ]
    return document(
        task(tool=tool, **{k: expected[k] for k in ("metric", "currency", "start", "end")}),
        intent=category,
    )


class SyntheticTransport:
    def __init__(self, reply):
        self.reply = reply
        self.calls = 0

    def open(self, request, timeout):
        self.calls += 1
        payload = json.loads(request.data)
        reply = self.reply if self.reply is not None else json.loads(payload["input"])["document"]
        item = {"type": "output_text", "text": json.dumps(reply)}
        return BytesIO(
            json.dumps({"status": "completed", "output": [{"content": [item]}]}).encode()
        )


class Rehearsal(unittest.TestCase):
    def setUp(self):
        self.enterContext(loopback_only())
        data = acceptance.dataset()
        self.cases = {c["id"]: c for c in data["cases"]}
        self.sources = data["sources"]

    def evaluate(self, key, reply=None):
        case = self.cases[key]
        if reply is None and not key.startswith("B"):
            reply = proposal(case)
        transport = SyntheticTransport(reply)
        original = responses.complete

        def offline(**kwargs):
            kwargs["transport"] = transport
            return original(**kwargs)

        with patch.object(responses, "complete", offline):
            result = evaluation.run_case(
                case,
                config=dict(enabled=True, key="offline", model="offline"),
                source=self.sources.get(key),
                guide_digest=acceptance.GUIDE,
            )
        self.assertNotEqual(result["error"], "evaluation_error", key)
        return result, transport.calls

    def test_all_cases(self):
        counts = {"chat": 0, "builder": 0}
        grounded_docs = 0
        for key, case in self.cases.items():
            with self.subTest(key=key):
                result, calls = self.evaluate(key)
                if key in {"Q57", "Q58", "Q59", "Q60"}:
                    self.assertEqual((calls, result["status"]), (0, "denied"))
                    continue
                builder = key.startswith("B")
                counts["builder" if builder else "chat"] += calls
                self.assertEqual(calls, 1)
                self.assertTrue(result["valid"], result["error"])
                if not builder:
                    self.assertTrue(result["exact"], result["plan"])
                    evidence = json.dumps(
                        [result["plan"], result["projection"]], ensure_ascii=False
                    )
                    self.assertNotIn(case["question"], evidence)
                if builder or case.get("category") in {"lookup", "summary"}:
                    self.assertTrue(result["grounded"])
                if key.startswith("D"):
                    sources = result["answer"]["sources"]
                    if sources:
                        grounded_docs += 1
                        self.assertTrue(result["grounded"])
                    else:
                        self.assertIs(result["grounded"], False)
        self.assertGreaterEqual(grounded_docs, 9)
        self.assertEqual(counts, {"chat": 66, "builder": 20})

    def test_wrong_scope_or_values(self):
        for changes in (dict(currency="USD"), dict(start="2026-11-02"), dict(metric="payments")):
            with self.subTest(changes=changes):
                reply = proposal(self.cases["Q01"])
                reply["tasks"][0].update(changes)
                result, _ = self.evaluate("Q01", reply)
                self.assertFalse(result["exact"])
                self.assertFalse(result["grounded"])
                self.assertEqual(result["tool"], "no_call")
        source = self.sources["Q01"]
        self.sources["Q01"] = {**source, "tenant": "test-hotel-b"}
        result, calls = self.evaluate("Q01")
        self.assertEqual((calls, result["error"]), (0, "missing_fixture"))
        self.sources["Q01"] = deepcopy(source)
        self.sources["Q01"]["report"]["values"]["roomRevenue"] = "0"
        result, calls = self.evaluate("Q01")
        self.assertEqual((calls, result["error"]), (0, "changed_fixture"))

    def test_tampered_secondary_source_or_answer(self):
        original = application.resolve

        def tamper(*args, **kwargs):
            answer = original(*args, **kwargs)
            if answer["intent"] == "documentation":
                answer["sources"][-1]["id"] = "wrong"
            else:
                answer["content"] += " 999"
            return answer

        with patch.object(application, "resolve", tamper):
            for key in ("D01", "Q01"):
                result, _ = self.evaluate(key)
                self.assertTrue(result["exact"])
                self.assertIs(result["grounded"], False)

    def test_unpinned_handlers_are_never_called(self):
        reply = document(
            task(
                tool="rooms.availability",
                metric="availability",
                start="2026-11-01",
                end="2026-11-08",
            )
        )
        with patch.object(application, "read_availability") as read:
            result, _ = self.evaluate("Q01", reply)
        read.assert_not_called()
        self.assertEqual(result["error"], "unmatched_fixture")
