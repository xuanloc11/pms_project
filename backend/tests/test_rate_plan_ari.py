from copy import deepcopy
from datetime import date
from decimal import Decimal
from uuid import UUID

from flask import g
from sqlalchemy import select

from pms_api.catalog.models import DailyPlanRate, RoomRatePlan
from pms_api.channels.models import ChannelConnection
from pms_api.channels.service import ari_snapshot
from pms_api.core_models import Tenant
from pms_api.extensions import db
from pms_api.security import set_context
from tests.test_channels_integration import PROPERTY, REMOTE_RATE, ChannelTestCase


class IndependentPlanAriTests(ChannelTestCase):
    def test_rate_plan_prices_and_stop_sell_are_independent_with_one_availability(self):
        other = str(UUID(int=991))
        catalog = self.catalog

        def with_extra(resource, property_id):
            rows = catalog(resource, property_id)
            if resource == "rate_plans":
                child = deepcopy(rows[0])
                child["id"] = other
                rows.append(child)
            return rows

        self.provider.catalog.side_effect = with_extra
        with self.app.app_context():
            set_context(self.owner_id, self.tenant_id)
            g.tenant = db.session.get(Tenant, self.tenant_id)
            for identifier, remote, price in [("booking", REMOTE_RATE, 150), ("agoda", other, 250)]:
                db.session.add(
                    RoomRatePlan(
                        id=identifier,
                        tenant_id=self.tenant_id,
                        room_type_id="rt-a",
                        name=identifier,
                        channel=identifier,
                        base_price=price,
                        active=True,
                        remote_rate_plan_id=remote,
                        environment="staging",
                        property_id=PROPERTY,
                    )
                )
            db.session.flush()
            db.session.add(
                DailyPlanRate(
                    tenant_id=self.tenant_id,
                    rate_plan_id="booking",
                    date=date(2030, 1, 1),
                    price=Decimal("175.1234"),
                    stop_sell=True,
                )
            )
            db.session.flush()
            connection = db.session.scalar(select(ChannelConnection))
            availability, restrictions = ari_snapshot(
                self.tenant_id,
                connection,
                self.provider,
                {"start": "2030-01-01", "end": "2030-01-02"},
            )
            self.assertEqual(len(availability), 1)
            self.assertGreater(availability[0]["availability"], 0)
            values = {row["rate_plan_id"]: row for row in restrictions}
            self.assertEqual(values[REMOTE_RATE]["rate"], "175.1234")
            self.assertTrue(values[REMOTE_RATE]["stop_sell"])
            self.assertEqual(Decimal(values[other]["rate"]), Decimal("250"))
            self.assertFalse(values[other]["stop_sell"])
