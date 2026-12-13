"""Shared AI feature gates, independent of PostgreSQL and production credentials."""

import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as Row
from unittest.mock import Mock, patch

from flask import Flask, g

from pms_api import subscriptions as service
from pms_api.marketing import application as marketing


def plan(code="PRO", features=None):
    return Row(code=code, name=code or "Custom", features=features or {})


class AIFeatureTests(unittest.TestCase):
    def test_defaults_require_pro_or_explicit_plan_grant(self):
        for row, expected in (
            (None, False),
            (plan("FREE"), False),
            (plan(None), False),
            (plan(), True),
            (plan(features={"AI_MARKETING_PAGES": False}), False),
            (plan("FREE", {"AI_MARKETING_PAGES": True}), True),
        ):
            with self.subTest(plan=row):
                self.assertEqual(service.plan_feature_values(row)["AI_MARKETING_PAGES"], expected)
        self.assertTrue(service.default_features("PRO")["AI_MARKETING_PAGES"])
        self.assertFalse(service.default_features("FREE")["AI_MARKETING_PAGES"])

    def resolve(self, *, code="PRO", overrides=(), controls=(), blocked=None, write=False):
        app = Flask(__name__)
        session = Mock()
        session.scalars.side_effect = (
            [list(overrides), list(controls)] if not blocked else [list(controls)]
        )
        with (
            app.test_request_context(),
            patch.object(service.db, "session", session),
            patch.object(
                service, "entitlement", return_value={"plan": plan(code), "blockedReason": blocked}
            ),
        ):
            g.tenant = Row(id="hotel-a", status="active")
            return service.effective_features("hotel-a", for_write=write)

    def test_global_disable_wins_over_pro_and_tenant_grant(self):
        grant = Row(code="AI_MARKETING_PAGES", enabled=True, expires_at=None)
        control = Row(code="AI_MARKETING_PAGES", enabled_global=False)
        self.assertFalse(self.resolve(overrides=[grant], controls=[control])["AI_MARKETING_PAGES"])

    def test_valid_tenant_grant_and_revoke_override_plan(self):
        grant = Row(code="AI_MARKETING_PAGES", enabled=True, expires_at=None)
        revoke = Row(code="AI_MARKETING_PAGES", enabled=False, expires_at=None)
        self.assertTrue(self.resolve(code="FREE", overrides=[grant])["AI_MARKETING_PAGES"])
        self.assertFalse(self.resolve(overrides=[revoke])["AI_MARKETING_PAGES"])

    def test_expired_grant_cannot_enable_free_plan(self):
        grant = Row(
            code="AI_MARKETING_PAGES",
            enabled=True,
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        )
        self.assertFalse(self.resolve(code="FREE", overrides=[grant])["AI_MARKETING_PAGES"])

    def test_blocked_subscription_cannot_write(self):
        self.assertFalse(self.resolve(blocked="suspended", write=True)["AI_MARKETING_PAGES"])

    def test_marketing_uses_explicit_tenant_shared_resolver(self):
        with patch.object(
            service, "effective_features", return_value={"AI_MARKETING_PAGES": False}
        ) as resolver:
            self.assertFalse(marketing.feature_enabled("hotel-a"))
            resolver.assert_called_once_with("hotel-a")
        with patch.object(service, "effective_features", return_value={}):
            self.assertFalse(marketing.feature_enabled("hotel-a"))

    def test_all_marketing_actions_use_shared_feature(self):
        for action in ("view", "write", "review", "publish", "unpublish", "generate"):
            self.assertEqual(service.ACTION_FEATURES["marketing." + action], "AI_MARKETING_PAGES")

    def test_worker_resolves_entitlements_without_an_http_request(self):
        app = Flask(__name__)
        session = Mock()
        now = datetime.now(timezone.utc)
        row = plan()
        row.active = True
        sub = Row(
            status="active", start_date=now - timedelta(days=1), end_date=now + timedelta(days=1)
        )
        session.execute.return_value.one_or_none.return_value = (sub, row)
        session.scalars.side_effect = [[], []]
        with app.app_context(), patch.object(service.db, "session", session):
            g.tenant = Row(id="hotel-a", status="active")
            self.assertTrue(service.effective_features("hotel-a")["AI_MARKETING_PAGES"])


class EntitlementCompatibilityTests(unittest.TestCase):
    def test_hidden_legacy_flags_remain_enforced_and_new_plans_do_not_gain_them(self):
        row = plan(features={"MULTI_CURRENCY": False, "VOUCHER_PROMO": False})
        values = service.plan_feature_values(row)
        self.assertFalse(values["MULTI_CURRENCY"])
        self.assertFalse(values["VOUCHER_PROMO"])
        self.assertFalse(service.default_features("CUSTOM")["MULTI_CURRENCY"])
        self.assertEqual(service.feature_values({"VOUCHER_PROMO": False}), {"VOUCHER_PROMO": False})

    def test_subscription_timestamps_are_stable_across_database_timezone_offsets(self):
        instant = datetime(2026, 12, 12, 7, 30, tzinfo=timezone(timedelta(hours=7)))
        self.assertEqual(service.utc_text(instant), "2026-12-12T00:30:00+00:00")
        self.assertEqual(
            service.utc_text(instant), service.utc_text(instant.astimezone(timezone.utc))
        )
        self.assertIsNone(service.utc_text(None))
