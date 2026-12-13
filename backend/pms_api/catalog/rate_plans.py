"""HTTP adapters: authorize, then delegate to the application service."""

from common import CommonMethodView
from pms_api.security import require_tenant

from . import rate_plans_application as application


class SaveRoomRatePlanView(CommonMethodView):
    @staticmethod
    @require_tenant("settings.write")
    def dispatch_request(tenant_id):
        return application.handle_save_room_rate_plan(tenant_id)


class SavePlanPricesView(CommonMethodView):
    @staticmethod
    @require_tenant("settings.write")
    def dispatch_request(tenant_id, plan_id):
        return application.handle_save_plan_prices(tenant_id, plan_id)


class DirectRatePlansView(CommonMethodView):
    @staticmethod
    @require_tenant("reservations.write")
    def dispatch_request(tenant_id):
        return application.handle_direct_rate_plans(tenant_id)


def __getattr__(name):
    return getattr(application, name)
