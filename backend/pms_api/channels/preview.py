"""HTTP adapters: authorize, then delegate to the application service."""

from common import CommonMethodView
from pms_api.channels.access import require_channel_access

from . import preview_application as application


class AriPreviewView(CommonMethodView):
    @staticmethod
    @require_channel_access("channels.view")
    def dispatch_request(tenant_id):
        return application.handle_ari_preview(tenant_id)


def __getattr__(name):
    return getattr(application, name)
