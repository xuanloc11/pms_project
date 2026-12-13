"""HTTP adapters: authorize, then delegate to the application service."""

from common import CommonMethodView
from pms_api.security import require_tenant

from . import rate_bulk_application as application


class PreviewRateBulkView(CommonMethodView):
    @staticmethod
    @require_tenant("settings.write")
    def dispatch_request(tenant_id):
        return application.handle_preview_rate_bulk(tenant_id)


class SaveRateBulkView(CommonMethodView):
    @staticmethod
    @require_tenant("settings.write")
    def dispatch_request(tenant_id):
        return application.handle_save_rate_bulk(tenant_id)


def __getattr__(name):
    return getattr(application, name)
