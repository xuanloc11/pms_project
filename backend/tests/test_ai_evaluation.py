"""The acceptance harness must stay read-only and never expose the API key."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from pms_api.ai.evaluation import run_case
from pms_api.ai.responses import ProviderError
from pms_api.chatbot.knowledge import guide_digest


def sample(name, index):
    directory = Path(__file__).resolve().parents[2] / "testing" / "evaluation"
    return json.loads((directory / name).read_text(encoding="utf-8"))[index]


class EvaluationTests(unittest.TestCase):
    def evaluate(self, case, **kwargs):
        config = {"key": "test-only-secret", "enabled": True, "model": "test"}
        result = run_case(case, config=config, **kwargs)
        self.assertNotIn(config["key"], json.dumps(result))
        return result

    @patch("pms_api.ai.responses.complete")
    def test_synthetic_permission_denial_and_missing_fixture_make_no_call(self, complete):
        case = sample("chatbot-60.json", 56)
        self.assertEqual(self.evaluate(case)["status"], "skipped")
        source = {"status": 403, "role": case["role"], "tenant": "test-hotel-a"}
        result = self.evaluate(case, source=source)
        self.assertEqual(result["status"], "denied")
        self.assertFalse(result["attempted"])
        self.assertEqual(self.evaluate(sample("chatbot-60.json", 0))["error"], "missing_fixture")
        complete.assert_not_called()

    @patch("pms_api.ai.responses.complete")
    def test_guide_approval_is_never_implicit(self, complete):
        case = sample("documentation-10.json", 0)
        complete.return_value = (
            {
                "intent": "documentation",
                "contextMode": "new",
                "topic": case["expected"]["topic"],
                "tasks": [],
                "suggestions": [],
                "question": "",
            },
            {"total_tokens": 14},
        )
        unapproved = self.evaluate(case)
        self.assertIs(unapproved["grounded"], False)
        self.assertEqual(unapproved["answer"]["sources"], [])
        result = self.evaluate(case, guide_digest=guide_digest())
        self.assertTrue(result["grounded"])
        self.assertEqual(result["usage"]["total_tokens"], 14)
        self.assertNotIn(case["question"], json.dumps(result["projection"], ensure_ascii=False))

    @patch("pms_api.ai.responses.complete")
    def test_provider_unknown_is_never_retried(self, complete):
        complete.side_effect = ProviderError("provider_timeout", unknown=True)
        result = self.evaluate(sample("builder-20.json", 0))
        self.assertTrue(result["attempted"])
        self.assertTrue(result["unknown"])
        self.assertFalse(result["valid"])
        complete.assert_called_once()

    @patch("pms_api.ai.responses.complete")
    def test_builder_rejects_invented_claim_and_keeps_usage(self, complete):
        def invent(**kwargs):
            proposal = json.loads(kwargs["input_data"])["document"]
            proposal["sections"][0]["body"] = "Free helicopter transfers"
            return proposal, {"total_tokens": 99}

        complete.side_effect = invent
        result = self.evaluate(sample("builder-20.json", 0))
        self.assertEqual(result["error"], "unsupported_business_claim")
        self.assertTrue(result["received"])
        self.assertEqual(result["usage"]["total_tokens"], 99)
        self.assertIsNone(result["answer"])
