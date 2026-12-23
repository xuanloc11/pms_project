"""The API key and the provider transport stay on the authenticated backend."""

import json

from flask import current_app, g, jsonify, request
from sqlalchemy import select

from common import ApiError

from ..extensions import db
from ..security import payload, require_tenant
from . import hotel_context, service
from .application import resolve
from .models import ChatbotRequest, utcnow
from .tools import authorize_replay


@require_tenant("chatbot.view")
def config(tenant_id):
    return jsonify(service.configuration())


@require_tenant("chatbot.send")
def context_preview(tenant_id):
    data = service.validate(payload())
    settings = g.tenant.settings or {}
    plan = service.calendar_plan(
        data,
        {
            "timezone": settings.get("timezone", "Asia/Ho_Chi_Minh"),
            "currency": settings.get("currency", "VND"),
        },
    )
    if plan is None:
        return jsonify(handled=False)
    # This endpoint only returns clarification. It never reads business reports,
    # persists prompts, reserves paid usage, or accepts client identity/settings.
    answer = resolve(tenant_id, plan, locale=data["locale"])
    return jsonify(
        handled=True,
        reply={
            "role": "assistant",
            "origin": "calendar",
            "intent": answer["intent"],
            "status": answer["status"],
            "requiredData": answer["requiredData"],
            "content": answer["content"],
            "action": answer["action"],
            "sources": [],
            "suggestedQuestions": answer.get("suggestedQuestions", []),
            "missingParameters": answer.get("missingParameters", []),
            "proposedPeriod": answer.get("proposedPeriod"),
        },
    )


@require_tenant("chatbot.send")
def messages(tenant_id):
    data = service.validate(payload())
    user_id = g.user.id
    memory = service.conversation_state(tenant_id, user_id, data)
    row, replay = service.reserve(
        tenant_id, user_id, request.headers.get("Idempotency-Key", ""), data
    )
    if replay:
        saved_answer = service.decode_answer(row)
        authorize_replay(tenant_id, saved_answer.get("requiredAction"))
        return jsonify(service.result(row))
    row_id, model = row.id, row.model
    # Copy primitives before commit expires ORM objects; provider IO holds no DB transaction.
    settings = g.tenant.settings or {}
    from ..security import ROLE_ACTIONS
    from ..subscriptions import effective_features
    from .tools import TOOL_REGISTRY

    features = effective_features(tenant_id)
    feature_for = {
        "reports.view": "REPORTS_BASIC",
        "rooms.view": "ROOM_DIAGRAM",
        "reservations.view": "RESERVATION_VIEW",
        "housekeeping.view": "HOUSEKEEPING",
    }
    allowed_tools = [
        name
        for name, tool in TOOL_REGISTRY.items()
        if (g.role == "HOTEL_OWNER" or tool["permission"] in ROLE_ACTIONS.get(g.role, set()))
        and features.get(feature_for.get(tool["permission"]), True)
    ]
    provider_data = {
        **data,
        "_system": {
            "timezone": settings.get("timezone", "Asia/Ho_Chi_Minh"),
            "currency": settings.get("currency", "VND"),
            "tools": allowed_tools,
        },
    }
    if memory:
        provider_data["_state"] = memory
    provider_data["_hotelContext"] = hotel_context.build(tenant_id, settings, allowed_tools)
    # Persist quota/idempotency before transport, and release the tenant lock.
    db.session.commit()
    answer, failure = None, None
    try:
        answer = service.respond(provider_data, model)
    except service.ProviderError as error:
        failure = error
    except Exception:
        failure = service.ProviderError("provider_outcome_unknown", unknown=True)
    finally:
        g.pop("chatbot_api_key", None)

    # A reply must not be delivered after membership/role/subscription revocation.
    @require_tenant("chatbot.send")
    def finish(tenant_id):
        saved = db.session.scalar(
            select(ChatbotRequest)
            .where(
                ChatbotRequest.tenant_id == tenant_id,
                ChatbotRequest.user_id == user_id,
                ChatbotRequest.id == row_id,
            )
            .with_for_update()
        )
        if saved is None:
            raise ApiError(404, "chatbot_request_missing", "Không tìm thấy yêu cầu trò chuyện.")
        if saved.status != "running":
            raise ApiError(409, "chatbot_outcome_unknown", "Trạng thái yêu cầu đã thay đổi.")
        if not service.available():
            saved.status, saved.error_code = "failed", "chatbot_disabled"
            db.session.commit()
            raise ApiError(503, "chatbot_disabled", "Trợ lý đã được tắt trong khi xử lý.")
        if failure:
            saved.status = "unknown" if failure.unknown else "failed"
            saved.error_code = failure.code
            db.session.commit()
            raise ApiError(
                503,
                "chatbot_outcome_unknown" if failure.unknown else "chatbot_provider_failed",
                "Chưa thể nhận phản hồi từ trợ lý. Yêu cầu không được tự động gửi lại.",
            )
        # Resolve only after authentication/entitlements are rechecked. No provider IO here.
        try:
            if not isinstance(answer, dict):
                raise ApiError(
                    503, "chatbot_invalid_plan", "Trợ lý chưa trả về kế hoạch tra cứu hợp lệ."
                )
            resolved = resolve(
                tenant_id,
                answer,
                guide_digest=current_app.config.get("CHATBOT_APPROVED_GUIDE_SHA256"),
                locale=data["locale"],
            )
        except ApiError as error:
            saved.status, saved.error_code = "failed", error.code
            db.session.commit()
            raise
        except ValueError, TypeError, KeyError, RuntimeError:
            saved.status, saved.error_code = "failed", "chatbot_tool_failed"
            db.session.commit()
            raise ApiError(
                503,
                "chatbot_tool_failed",
                "Công cụ tra cứu tạm thời không khả dụng. Vui lòng mở báo cáo để đối chiếu.",
            ) from None
        resolved["policyVersion"] = service.POLICY_VERSION
        resolved["conversationState"] = answer.get("conversationState")
        resolved["retrievedAt"] = next(
            (source["asOf"] for source in resolved.get("sources", []) if source.get("asOf")),
            utcnow().isoformat(),
        )
        resolved["timezone"] = (g.tenant.settings or {}).get("timezone", "Asia/Ho_Chi_Minh")
        from ..security import audit

        audit(
            "chatbot.resolve",
            "chatbot_request",
            saved.id,
            {
                "intent": resolved["intent"],
                "toolCalls": resolved.get("toolCalls", []),
                "sources": resolved.get("sources", []),
                "verification": resolved.get("verification"),
            },
        )
        saved.status, saved.answer = "completed", json.dumps(resolved, ensure_ascii=False)
        db.session.flush()
        return jsonify(service.result(saved))

    g.pop("user", None)
    g.pop("auth_session", None)
    return finish(tenant_id)
