"""Loopback-only Playwright host: real AI HTTP modules on disposable SQLite.

Never imported by the production factory. Provider/report results are explicitly
synthetic. This verifies browser-to-Flask behavior, not PostgreSQL RLS or OpenAI.
"""

import copy
import importlib.util
import os
import sqlite3
import sys
import threading
from datetime import timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
fixture = BACKEND / "pms_api/marketing/tests/test_marketing.py"
spec = importlib.util.spec_from_file_location("browser_sqlite_fixture", fixture)
support = importlib.util.module_from_spec(spec)
spec.loader.exec_module(support)

from flask import jsonify, request  # noqa: E402

from pms_api.ai.responses import ProviderError  # noqa: E402
from pms_api.chatbot import application, service  # noqa: E402
from pms_api.chatbot.domain import private_query, validate_plan  # noqa: E402
from pms_api.chatbot.models import ChatbotRequest  # noqa: E402, F401
from pms_api.chatbot.urls import chatbot  # noqa: E402
from pms_api.marketing import generation  # noqa: E402
from pms_api.marketing.models import MarketingGeneration  # noqa: E402


def main():
    host = support.MarketingTests("runTest")
    host.setUp()
    app, db = host.app, support.db
    app.register_blueprint(chatbot)
    from cryptography.fernet import Fernet

    from pms_api.admin.urls import admin

    app.register_blueprint(admin)
    app.config["AI_SETTINGS_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
    from datetime import UTC, datetime

    for index in range(2):
        db.session.add(
            support.core_models.MetricMeasurement(
                id=f"synthetic-metric-{index}",
                run_id=f"synthetic-run-{index}",
                metric_code="M04",
                environment="synthetic_ui",
                status="passed",
                measured_at=datetime.now(UTC) - timedelta(minutes=2 - index),
                value=100,
                unit="percent",
                total=50,
                passed=50,
                failed=0,
                skipped=0,
                evidence={
                    "kind": "integration",
                    "sha256": "a" * 64,
                    "note": "Synthetic UI fixture; not acceptance evidence",
                    "limitations": [],
                },
                fingerprint=str(index) * 64,
                recorded_by="system",
            )
        )
    db.session.commit()
    app.config["CORS_ORIGINS"] = ["http://127.0.0.1:4177"]
    app.config.update(
        OPENAI_API_KEY="synthetic-only",
        OPENAI_CHAT_MODEL="synthetic-router",
        OPENAI_CHAT_DAILY_LIMIT=1000,
    )
    db.session.add(
        support.core_models.TenantUser(tenant_id="hotel-b", user_id="owner-a", role="HOTEL_OWNER")
    )
    db.session.commit()
    baseline = sqlite3.connect(":memory:", check_same_thread=False)

    def router(data, model):
        query = private_query(data["messages"][-1]["content"])
        words = set(query["terms"])
        result = {
            "intent": "clarify",
            "metric": "none",
            "start": "",
            "end": "",
            "currency": "",
            "topic": "none",
        }
        if words & {"huong dan", "how"}:
            result.update(
                intent="documentation",
                topic="marketing" if words & {"landing", "marketing"} else "booking",
            )
        elif len(query["dates"]) == 2 and len(query["currencies"]) == 1:
            result.update(
                intent="lookup",
                metric="payments" if words & {"thanh toan", "payment"} else "revenue",
                start=query["dates"][0],
                end=query["dates"][1],
                currency=query["currencies"][0],
            )
        return validate_plan(result, query)

    service.respond = router

    @support.security.require_tenant("reports.view")
    def synthetic_report(tenant_id, plan):
        amount = "123.4567" if tenant_id == "hotel-a" else "987.6543"
        return {
            "values": {
                "roomRevenue": amount,
                "realizedRevenue": amount,
                "adr": amount,
                "servedNights": "1",
            },
            "rows": 30,
            "start": plan["start"],
            "end": plan["end"],
            "currency": plan["currency"],
            "asOf": "2026-12-12T00:00:00Z",
            "source": f"/api/tenants/{tenant_id}/reports/financial?start_date={plan['start']}&end_date={plan['end']}&currency={plan['currency']}",
        }

    application.read_report = synthetic_report

    @app.get("/__test__/health")
    def ready():
        return jsonify(status="ready", database="disposable SQLite", provider="synthetic")

    @app.post("/__test__/reset")
    def reset():
        if not app.testing or db.engine.dialect.name != "sqlite":
            raise RuntimeError("Refusing test reset outside SQLite")
        db.session.remove()
        with db.engine.connect() as conn:
            baseline.backup(conn.connection.driver_connection)
        return jsonify(reset=True)

    @app.post("/__test__/identity")
    def identity():
        actor = request.get_json().get("actor", "owner-a")
        if actor not in {"owner-a", "owner-b", "desk", "system"}:
            return jsonify(error={"message": "Unknown synthetic actor"}), 422
        response = jsonify(actor=actor, csrfToken="csrf")
        response.set_cookie("pms_session", actor, httponly=True, samesite="Lax")
        return response

    @app.get("/api/tenants/<tenant_id>/workspace")
    @support.security.require_tenant("workspace.view")
    def synthetic_workspace(tenant_id):
        from pms_api.chatbot.workspace import workspace_context

        # The browser host has no real hotel catalog; these are explicit fixture
        # snapshots. Production uses the already-assembled workspace response.
        snapshot = {
            "settings": {"timezone": "Asia/Ho_Chi_Minh", "currency": "VND"},
            "features": dict.fromkeys(
                ["ROOM_DIAGRAM", "HOUSEKEEPING", "RESERVATION_VIEW", "REPORTS_BASIC"], True
            ),
            "rooms": [
                {"id": str(n), "active": True, "condition": "dirty" if n == 0 else "clean"}
                for n in range(2 if tenant_id == "hotel-a" else 4)
            ],
            "bookings": [],
        }
        return jsonify(
            chatbotWorkspace=workspace_context(
                snapshot,
                tenant_id=tenant_id,
                actor_id=support.security.g.user.id,
                role=support.security.g.role,
            )
        )

    @app.post("/__test__/shutdown")
    def shutdown():
        threading.Timer(0.1, lambda: os._exit(0)).start()
        return jsonify(stopped=True)

    @app.post("/__test__/process-ai")
    def process_ai():
        mode = request.get_json().get("mode", "success")
        if mode == "queue-timeout":
            for row in db.session.query(MarketingGeneration).filter_by(status="queued"):
                row.created_at = generation.utcnow() - timedelta(seconds=31)
            db.session.commit()
            return jsonify(processed=True)

        def provider(snapshot):
            if mode == "failure":
                raise ProviderError("provider_rejected")
            if mode == "timeout":
                raise ProviderError("provider_timeout", unknown=True)
            proposal = copy.deepcopy(snapshot["document"])
            proposal["sections"][0]["body"] = "Đề xuất tổng hợp từ dữ liệu giả lập được duyệt."
            return proposal, {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

        generation.process_one("hotel-a", provider=provider)
        return jsonify(processed=True)

    host.ready()
    db.session.remove()
    with db.engine.connect() as conn:
        conn.connection.driver_connection.backup(baseline)

    # One request at a time keeps the in-memory SQLite fixture deterministic.
    app.run(host="127.0.0.1", port=5091, debug=False, use_reloader=False, threaded=False)


if __name__ == "__main__":
    from scripts.test_network import loopback_only

    with loopback_only():
        main()
