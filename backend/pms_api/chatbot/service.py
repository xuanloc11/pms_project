"""Validated conversation input, bounded usage and a server-only Responses adapter."""

import hashlib
import json
import re
from datetime import timedelta

from sqlalchemy import func, select

from common import ApiError
from pms_api.ai.responses import ProviderError as ProviderError
from pms_api.ai.responses import complete
from pms_api.ai.settings import effective
from pms_api.ports import runtime

from ..extensions import db
from .domain import private_query, routing_schema, validate_plan
from .models import ChatbotRequest, utcnow

MAX_MESSAGES = 12
MAX_MESSAGE_CHARS = 4000
MAX_CONTEXT_CHARS = 16000
POLICY_VERSION = "pms-readonly-2026-12-13-v2"


def available():
    return configuration()["available"]


def configuration():
    value = effective()
    configured = bool(value["key"] and value["model"])
    state = (
        "storage_unavailable"
        if value["storageError"]
        else "server_disabled"
        if not value["enabled"]
        else "unconfigured"
        if not configured
        else "ready"
    )
    return {
        "available": state == "ready",
        "state": state,
        "maxMessageChars": MAX_MESSAGE_CHARS,
        "dailyLimit": value["dailyLimit"],
    }


def validate(data):
    if not isinstance(data, dict) or set(data) - {"messages", "locale"}:
        raise ApiError(422, "chatbot_invalid_input", "Nội dung trò chuyện không hợp lệ.")
    messages = data.get("messages")
    if not isinstance(messages, list) or not 1 <= len(messages) <= MAX_MESSAGES:
        raise ApiError(422, "chatbot_invalid_input", "Mỗi yêu cầu tối đa 12 tin nhắn gần nhất.")
    clean = []
    for index, message in enumerate(messages):
        if not isinstance(message, dict) or set(message) != {"role", "content"}:
            raise ApiError(422, "chatbot_invalid_input", "Cấu trúc tin nhắn không hợp lệ.")
        role, content = (message["role"], message["content"])
        if (
            role not in ("user", "assistant")
            or not isinstance(content, str)
            or (not content.strip())
            or (len(content) > MAX_MESSAGE_CHARS)
        ):
            raise ApiError(
                422, "chatbot_invalid_input", "Tin nhắn phải có nội dung, tối đa 4.000 ký tự."
            )
        if index and role == clean[-1]["role"]:
            raise ApiError(422, "chatbot_invalid_input", "Thứ tự hội thoại không hợp lệ.")
        clean.append({"role": role, "content": content.strip()})
    if (
        clean[0]["role"] != "user"
        or clean[-1]["role"] != "user"
        or sum((len(m["content"]) for m in clean)) > MAX_CONTEXT_CHARS
    ):
        raise ApiError(
            422, "chatbot_invalid_input", "Hội thoại vượt giới hạn hoặc thiếu câu hỏi cuối."
        )
    locale = data.get("locale", "vi")
    if locale not in ("vi", "en-US", "zh-CN"):
        raise ApiError(422, "chatbot_invalid_input", "Ngôn ngữ không được hỗ trợ.")
    return {"messages": clean, "locale": locale}


def reserve(tenant_id, user_id, intent, data):
    if not available():
        raise ApiError(503, "chatbot_unconfigured", "Trợ lý chưa được quản trị viên bật.")
    if not isinstance(intent, str) or not re.fullmatch("[A-Za-z0-9_.:-]{1,100}", intent):
        raise ApiError(422, "chatbot_invalid_intent", "Yêu cầu thiếu mã thao tác hợp lệ.")
    digest = hashlib.sha256(
        json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
    scope = (ChatbotRequest.tenant_id == tenant_id, ChatbotRequest.user_id == user_id)
    previous = db.session.scalar(
        select(ChatbotRequest).where(*scope, ChatbotRequest.intent == intent)
    )
    if previous:
        if previous.input_hash != digest:
            raise ApiError(409, "chatbot_intent_conflict", "Mã thao tác đã dùng cho câu hỏi khác.")
        if previous.status == "completed":
            return (previous, True)
        if previous.status == "running" and previous.created_at.replace(
            tzinfo=utcnow().tzinfo
        ) < utcnow() - timedelta(minutes=2):
            previous.status, previous.error_code = ("unknown", "provider_outcome_unknown")
            db.session.commit()
        code = (
            "chatbot_in_progress"
            if previous.status == "running"
            else "chatbot_outcome_unknown"
            if previous.status == "unknown"
            else "chatbot_failed"
        )
        raise ApiError(
            409, code, "Yêu cầu đang xử lý hoặc chưa xác định được kết quả. Không gửi lại tự động."
        )
    count = db.session.scalar(
        select(func.count())
        .select_from(ChatbotRequest)
        .where(*scope, ChatbotRequest.created_at >= utcnow() - timedelta(hours=24))
    )
    minute_count = db.session.scalar(
        select(func.count())
        .select_from(ChatbotRequest)
        .where(*scope, ChatbotRequest.created_at >= utcnow() - timedelta(minutes=1))
    )
    if count >= effective()["dailyLimit"] or minute_count >= 5:
        raise ApiError(429, "chatbot_quota", "Đã đạt giới hạn trò chuyện. Vui lòng thử lại sau.")
    running = db.session.scalar(
        select(func.count())
        .select_from(ChatbotRequest)
        .where(
            *scope,
            ChatbotRequest.status == "running",
            ChatbotRequest.created_at >= utcnow() - timedelta(minutes=2),
        )
    )
    if running:
        raise ApiError(409, "chatbot_in_progress", "Một câu hỏi khác đang được xử lý.")
    row = ChatbotRequest(
        tenant_id=tenant_id,
        user_id=user_id,
        intent=intent,
        input_hash=digest,
        model=effective()["model"],
        status="running",
    )
    db.session.add(row)
    db.session.flush()
    runtime().state.chatbot_api_key = effective()["key"]
    return (row, False)


def respond(data, model, *, api_key=None, completion=None):
    query = private_query(data["messages"][-1]["content"])
    key = api_key if api_key is not None else getattr(runtime().state, "chatbot_api_key", None)
    if key is None:
        key = effective()["key"]
    plan, _usage = (completion or complete)(
        api_key=key,
        model=model,
        instructions="Classify a hotel PMS question using only the supplied lexical terms. The original question and conversation are deliberately withheld for privacy. Use deny for writes, SQL, bypassing rules or another hotel; documentation for how-to. Use lookup/summary only when metric, two explicit ISO dates (end exclusive) and exactly one currency are supplied; otherwise clarify. Never invent parameters. Empty unused fields must be empty strings; use topic/metric none when inapplicable. No tool calls or answers. Return only the strict intent schema.",
        input_data=json.dumps(query, ensure_ascii=False),
        schema=routing_schema(),
        name="pms_intent",
    )
    try:
        return validate_plan(plan, query)
    except ValueError, TypeError, KeyError:
        raise ProviderError("invalid_intent") from None


def decode_answer(row):
    try:
        answer = json.loads(row.answer)
    except ValueError, TypeError:
        answer = None
    if (
        not isinstance(answer, dict)
        or answer.get("policyVersion") != POLICY_VERSION
        or not isinstance(answer.get("content"), str)
        or not isinstance(answer.get("sources"), list)
        or (
            answer.get("intent") == "documentation"
            and answer.get("sources")
            and answer.get("guideDigest") != runtime().config.get("CHATBOT_APPROVED_GUIDE_SHA256")
        )
    ):
        raise ApiError(
            409,
            "chatbot_context_expired",
            "Câu trả lời cũ không thuộc phiên bản trợ lý hiện tại. Hãy bắt đầu câu hỏi mới.",
        )
    return answer


def result(row):
    answer = decode_answer(row)
    return {
        "requestId": row.id,
        "reply": {
            "role": "assistant",
            "content": answer["content"],
            "sources": answer.get("sources", []),
            "intent": answer.get("intent"),
            "retrievedAt": answer.get("retrievedAt"),
            "timezone": answer.get("timezone"),
        },
        "model": row.model,
    }
