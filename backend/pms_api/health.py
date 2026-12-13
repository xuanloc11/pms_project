"""HTTP adapters: authorize, then delegate to the application service."""

from common import CommonMethodView
from pms_api.security import require_system

from . import health_application as application


class LivenessView(CommonMethodView):
    @staticmethod
    def dispatch_request():
        return application.handle_liveness()


class ReadinessView(CommonMethodView):
    @staticmethod
    def dispatch_request():
        return application.handle_readiness()


class OperationsView(CommonMethodView):
    @staticmethod
    @require_system()
    def dispatch_request():
        return application.handle_operations()


def __getattr__(name):
    return getattr(application, name)
