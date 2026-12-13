"""HTTP adapters: authorize, then delegate to the application service."""

from common import CommonMethodView
from pms_api.channels.access import require_channel_access

from . import history_application as application


class JobsView(CommonMethodView):
    @staticmethod
    @require_channel_access("channels.view")
    def dispatch_request(tenant_id):
        return application.handle_jobs(tenant_id)


class JobDetailView(CommonMethodView):
    @staticmethod
    @require_channel_access("channels.view")
    def dispatch_request(tenant_id, job_id):
        return application.handle_job_detail(tenant_id, job_id)


def __getattr__(name):
    return getattr(application, name)
