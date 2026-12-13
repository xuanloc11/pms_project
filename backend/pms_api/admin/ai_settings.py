"""HTTP authorization boundary for system-owned AI configuration."""

from common import CommonMethodView
from pms_api.security import require_system

from . import ai_settings_application as application


class AISettingsView(CommonMethodView):
    @staticmethod
    @require_system(super_only=True)
    def dispatch_request():
        return application.handle_settings()


class MarketingAISettingsView(CommonMethodView):
    @staticmethod
    @require_system(super_only=True)
    def dispatch_request():
        return application.handle_settings("marketing")
