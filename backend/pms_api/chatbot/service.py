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
from . import planner
from .context import enrich, prepare
from .models import ChatbotRequest, utcnow

MAX_MESSAGES = 12
MAX_MESSAGE_CHARS = 4000
MAX_CONTEXT_CHARS = 16000
POLICY_VERSION = "pms-private-stays-2026-12-24-v9"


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
        "calendarAvailable": True,
        "plannerVersion": planner.VERSION,
        "state": state,
        "maxMessageChars": MAX_MESSAGE_CHARS,
        "dailyLimit": value["dailyLimit"],
    }


def validate(data):
    if not isinstance(data, dict) or set(data) - {"messages", "locale", "previousRequestId"}:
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
    result = {"messages": clean, "locale": locale}
    if data.get("previousRequestId") is not None:
        reference = data["previousRequestId"]
        if not isinstance(reference, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,40}", reference):
            raise ApiError(422, "chatbot_invalid_context", "Mã hội thoại không hợp lệ.")
        result["previousRequestId"] = reference
    return result


def conversation_state(tenant_id, user_id, data):
    reference = data.get("previousRequestId")
    if not reference:
        return None
    row = db.session.scalar(
        select(ChatbotRequest).where(
            ChatbotRequest.tenant_id == tenant_id,
            ChatbotRequest.user_id == user_id,
            ChatbotRequest.id == reference,
            ChatbotRequest.status == "completed",
            ChatbotRequest.created_at >= utcnow() - timedelta(hours=24),
        )
    )
    if row is None:
        raise ApiError(
            409,
            "chatbot_context_expired",
            "Ngữ cảnh không còn hợp lệ trong khách sạn và tài khoản hiện tại. Hãy bắt đầu hội thoại mới.",
        )
    return decode_answer(row).get("conversationState")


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


def calendar_plan(data, system=None):
    """Only clarify calendar slots; never execute a report or call a provider."""
    state = prepare(data["messages"], system)
    if not state.get("calendar") or state["blocked"] or state["knowledgeQuery"]:
        return None
    if state["missing"] or state["metric"] == "none":
        return enrich(
            {
                "intent": "clarify",
                "metric": "none",
                "start": "",
                "end": "",
                "currency": "",
                "topic": "none",
            },
            state,
        )
    return None


def respond(data, model, *, api_key=None, completion=None, private_selection=None):
    system, memory = data.get("_system"), data.get("_state")
    # private_selection is a separate host argument. It is never part of data,
    # instructions, schema, user_input or the arguments passed to complete().
    memory = planner.public_memory(memory) if memory else None
    selected = planner.confirmed(memory, data["messages"][-1]["content"], system)
    if selected:
        result = planner.interpret(selected, data, system, memory, user_confirmed=True)
        if private_selection is not None:
            from .stays import bind_plan

            result = bind_plan(result, selected, private_selection, data.get("locale", "vi"))
        return result
    key = api_key if api_key is not None else getattr(runtime().state, "chatbot_api_key", None)
    if key is None:
        key = effective()["key"]
    plan, _usage = (completion or complete)(
        api_key=key,
        model=model,
        instructions=planner.INSTRUCTIONS,
        input_data=planner.user_input(data, system, memory),
        schema=planner.schema(),
        name="pms_business_plan",
    )
    try:
        result = planner.interpret(plan, data, system, memory)
        if private_selection is not None:
            from .stays import bind_plan

            result = bind_plan(result, plan, private_selection, data.get("locale", "vi"))
        return result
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
            "privateData": bool(answer.get("privateData")),
            "sources": answer.get("sources", []),
            "intent": answer.get("intent"),
            "status": answer.get("status"),
            "requiredData": answer.get("requiredData", []),
            "contextUpdate": planner.public_memory(answer.get("conversationState")),
            "retrievedAt": answer.get("retrievedAt"),
            "timezone": answer.get("timezone"),
            "action": answer.get("action", "RESPOND"),
            "missingParameters": answer.get("missingParameters", []),
            "proposedPeriod": answer.get("proposedPeriod"),
            "suggestedQuestions": answer.get("suggestedQuestions", []),
            "verification": answer.get("verification"),
            "toolCalls": answer.get("toolCalls", []),
        },
        "model": row.model,
    }
