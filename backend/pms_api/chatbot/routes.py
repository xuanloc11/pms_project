"""The API key and the provider transport stay on the authenticated backend."""

import json

from flask import current_app, g, jsonify, request
from sqlalchemy import select

from common import ApiError

from ..extensions import db
from ..security import payload, require_tenant
from . import service
from .application import resolve
from .models import ChatbotRequest, utcnow
from .tools import authorize_replay


@require_tenant("chatbot.view")
def config(tenant_id):
    return jsonify(service.configuration())


@require_tenant("chatbot.send")
def messages(tenant_id):
    data = service.validate(payload())
    user_id = g.user.id
    row, replay = service.reserve(
        tenant_id, user_id, request.headers.get("Idempotency-Key", ""), data
    )
    if replay:
        saved_answer = service.decode_answer(row)
        authorize_replay(tenant_id, saved_answer.get("requiredAction"))
        return jsonify(service.result(row))
    row_id, model = row.id, row.model
    # Persist quota/idempotency before transport, and release the tenant lock.
    db.session.commit()
    answer, failure = None, None
    try:
        answer = service.respond(data, model)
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
            )
        except ApiError as error:
            saved.status, saved.error_code = "failed", error.code
            db.session.commit()
            raise
        resolved["policyVersion"] = service.POLICY_VERSION
        resolved["retrievedAt"] = next(
            (source["asOf"] for source in resolved.get("sources", []) if source.get("asOf")),
            utcnow().isoformat(),
        )
        resolved["timezone"] = (g.tenant.settings or {}).get("timezone", "Asia/Ho_Chi_Minh")
        saved.status, saved.answer = "completed", json.dumps(resolved, ensure_ascii=False)
        db.session.flush()
        return jsonify(service.result(saved))

    g.pop("user", None)
    g.pop("auth_session", None)
    return finish(tenant_id)
