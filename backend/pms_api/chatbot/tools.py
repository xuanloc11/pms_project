"""Read-only report adapter. Identity comes exclusively from the authenticated host."""

from urllib.parse import urlencode

from pms_api.ports import runtime
from pms_api.security import require_tenant

MONEY_KEYS = (
    "roomRevenue",
    "realizedRevenue",
    "cashReceived",
    "cashRefunded",
    "netReceipts",
    "adr",
)


def read_report(tenant_id, plan):
    # Reuse the permission and entitlement checks protecting the corresponding API.
    @require_tenant("reports.view")
    def read(tenant_id):
        from pms_api.reports.application import handle_financial_report, handle_operating_report

        query = urlencode(
            {
                "start_date": plan["start"],
                "end_date": plan["end"],
                "currency": plan["currency"],
                "basis": "original",
            }
        )
        operational = plan["metric"] in {"occupancy", "bookings", "operations"}
        path = f"/api/tenants/{tenant_id}/reports/{'operations' if operational else 'financial'}?{query}"
        with runtime().request_scope(path, method="GET"):
            report = (handle_operating_report if operational else handle_financial_report)(
                tenant_id
            )
        # An allowlist projection also protects callers if the report later adds PII.
        summary = {
            k: str(report["summary"][k])
            for k in (
                *MONEY_KEYS,
                "servedNights",
                "bookings",
                "reservedNights",
                "capacityNights",
                "reservedOccupancyPercent",
            )
            if k in report["summary"]
        }
        return {
            "values": summary,
            "source": path,
            "currency": report["currency"],
            "start": report["start"],
            "end": report["end"],
            "asOf": report.get("asOf"),
            "rows": len(report.get("rows", [])),
            "series": [
                {
                    key: str(row[key])
                    for key in (
                        "date",
                        *MONEY_KEYS,
                        "servedNights",
                        "reservedNights",
                        "capacityNights",
                    )
                    if key in row
                }
                for row in report.get("rows", [])
            ],
        }

    return read(tenant_id)


def authorize_replay(tenant_id, required_action):
    if required_action:

        @require_tenant(required_action)
        def allowed(tenant_id):
            return True

        allowed(tenant_id)
