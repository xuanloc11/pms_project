"""Metric history authorization; customers never access system measurements."""

from common import CommonMethodView
from pms_api.security import require_system

from . import metrics_application as application


class MetricsView(CommonMethodView):
    @staticmethod
    @require_system()
    def dispatch_request():
        return application.handle_measurements()


class CreateMetricMeasurementView(CommonMethodView):
    @staticmethod
    @require_system(super_only=True)
    def dispatch_request():
        return application.handle_measurements()
