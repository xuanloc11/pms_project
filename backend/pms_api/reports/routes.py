"""HTTP adapters: authorize, then delegate to the application service."""

from common import CommonMethodView
from pms_api.security import require_tenant

from . import application as application


class DashboardView(CommonMethodView):
    @staticmethod
    @require_tenant("dashboard.view")
    def dispatch_request(tenant_id):
        return application.handle_dashboard(tenant_id)


class RevenueReportView(CommonMethodView):
    @staticmethod
    @require_tenant("reports.view")
    def dispatch_request(tenant_id):
        return application.handle_revenue_report(tenant_id)


class FinancialReportView(CommonMethodView):
    @staticmethod
    @require_tenant("reports.view")
    def dispatch_request(tenant_id):
        return application.handle_financial_report(tenant_id)


class BusinessReportView(CommonMethodView):
    @staticmethod
    @require_tenant("reports.advanced.view")
    def dispatch_request(tenant_id):
        return application.handle_business_report(tenant_id)


def __getattr__(name):
    return getattr(application, name)


class OperatingReportView(CommonMethodView):
    @staticmethod
    @require_tenant("reports.view")
    def dispatch_request(tenant_id):
        return application.handle_operating_report(tenant_id)
