"""HTTP adapters: authorize, then delegate to the application service."""

from common import CommonMethodView
from pms_api.security import require_tenant

from . import workspace_application as application


class WorkspaceView(CommonMethodView):
    @staticmethod
    @require_tenant("workspace.view")
    def dispatch_request(tenant_id):
        return application.handle_workspace(tenant_id)


def __getattr__(name):
    return getattr(application, name)
