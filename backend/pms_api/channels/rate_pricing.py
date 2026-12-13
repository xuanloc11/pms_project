"""HTTP adapters: authorize, then delegate to the application service."""

from common import CommonMethodView
from pms_api.channels.access import require_channel_access

from . import rate_pricing_application as application


class RateScheduleView(CommonMethodView):
    @staticmethod
    @require_channel_access("channels.view")
    def get(tenant_id, rate_plan_id):
        return application.handle_rate_schedule_get(tenant_id, rate_plan_id)

    @staticmethod
    @require_channel_access("channels.write")
    def put(tenant_id, rate_plan_id):
        return application.handle_rate_schedule_put(tenant_id, rate_plan_id)


def __getattr__(name):
    return getattr(application, name)
