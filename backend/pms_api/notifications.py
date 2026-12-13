"""HTTP adapters: authorize, then delegate to the application service."""

from common import CommonMethodView
from pms_api.security import require_tenant

from . import notifications_application as application


class InboxView(CommonMethodView):
    @staticmethod
    @require_tenant("notifications.view")
    def dispatch_request(tenant_id):
        return application.handle_inbox(tenant_id)


class ReadNotificationView(CommonMethodView):
    @staticmethod
    @require_tenant("notifications.view")
    def dispatch_request(tenant_id, notification_id):
        return application.handle_read_notification(tenant_id, notification_id)


class ReadAllView(CommonMethodView):
    @staticmethod
    @require_tenant("notifications.view")
    def dispatch_request(tenant_id):
        return application.handle_read_all(tenant_id)


class GetPreferencesView(CommonMethodView):
    @staticmethod
    @require_tenant("notifications.view")
    def dispatch_request(tenant_id):
        return application.handle_get_preferences(tenant_id)


class SetPreferencesView(CommonMethodView):
    @staticmethod
    @require_tenant("notifications.configure")
    def dispatch_request(tenant_id):
        return application.handle_set_preferences(tenant_id)


def __getattr__(name):
    return getattr(application, name)
