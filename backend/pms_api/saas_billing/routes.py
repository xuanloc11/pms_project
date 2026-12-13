"""HTTP adapters: authorize, then delegate to the application service."""

from common import CommonMethodView
from pms_api.security import require_system, require_tenant

from . import application as application


class ListInvoicesView(CommonMethodView):
    @staticmethod
    @require_system()
    def dispatch_request():
        return application.handle_list_invoices()


class TenantBillingView(CommonMethodView):
    @staticmethod
    @require_tenant("billing.view")
    def dispatch_request(tenant_id):
        return application.handle_tenant_billing(tenant_id)


class TenantInvoicesView(CommonMethodView):
    @staticmethod
    @require_tenant("billing.view")
    def dispatch_request(tenant_id):
        return application.handle_tenant_invoices(tenant_id)


class TenantInvoiceView(CommonMethodView):
    @staticmethod
    @require_tenant("billing.view")
    def dispatch_request(tenant_id, invoice_id):
        return application.handle_tenant_invoice(tenant_id, invoice_id)


class TenantBillingHistoryView(CommonMethodView):
    @staticmethod
    @require_tenant("billing.view")
    def dispatch_request(tenant_id):
        return application.handle_tenant_billing_history(tenant_id)


class CreateInvoiceView(CommonMethodView):
    @staticmethod
    @require_system()
    def dispatch_request():
        return application.handle_create_invoice()


class AddPaymentView(CommonMethodView):
    @staticmethod
    @require_system()
    def dispatch_request(invoice_id):
        return application.handle_add_payment(invoice_id)


class VoidInvoiceView(CommonMethodView):
    @staticmethod
    @require_system()
    def dispatch_request(invoice_id):
        return application.handle_void_invoice(invoice_id)


class RefundPaymentView(CommonMethodView):
    @staticmethod
    @require_system()
    def dispatch_request(invoice_id, payment_id):
        return application.handle_refund_payment(invoice_id, payment_id)


class OperationalAccessView(CommonMethodView):
    @staticmethod
    @require_system()
    def dispatch_request(tenant_id):
        return application.handle_operational_access(tenant_id)


class OverviewView(CommonMethodView):
    @staticmethod
    @require_system()
    def dispatch_request():
        return application.handle_overview()


def __getattr__(name):
    return getattr(application, name)
