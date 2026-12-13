"""Validate, encrypt and audit the Super Admin's chatbot configuration."""

import re

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from common import ApiError
from pms_api.ai.settings import cipher, effective, storage_ready
from pms_api.core_models import AIProviderSettings
from pms_api.extensions import db
from pms_api.ports import runtime
from pms_api.security import audit


def summary(provider="chatbot"):
    row = db.session.get(AIProviderSettings, provider)
    value = effective(provider)
    return {
        "enabled": row.enabled
        if row
        else bool(value["enabled"] and value["key"] and value["model"]),
        "model": value["model"],
        "dailyLimit": value["dailyLimit"],
        "apiKeyConfigured": bool(value["key"]),
        "storageReady": storage_ready(),
        "storageError": value["storageError"],
        "serverEnabled": runtime().config.get(
            "CHATBOT_ENABLED" if provider == "chatbot" else "MARKETING_ENABLED", True
        ),
        "version": row.version if row else 0,
    }


def handle_settings(provider="chatbot"):
    if runtime().request.method == "GET":
        return summary(provider)
    data = runtime().payload()
    required = {"enabled", "model", "dailyLimit", "version"}
    if set(data) - (required | {"apiKey", "clearApiKey", "useChatbotKey"}) or not required <= set(
        data
    ):
        raise ApiError(422, "invalid_ai_settings", "Cấu hình AI không hợp lệ.")
    if (
        type(data["enabled"]) is not bool
        or type(data["dailyLimit"]) is not int
        or not 1 <= data["dailyLimit"] <= 1000
        or type(data["version"]) is not int
        or data["version"] < 0
    ):
        raise ApiError(
            422, "invalid_ai_settings", "Trạng thái, phiên bản hoặc hạn mức không hợp lệ."
        )
    model, key, clear = data["model"], data.get("apiKey", ""), data.get("clearApiKey", False)
    if (
        not isinstance(model, str)
        or (model and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", model))
        or type(clear) is not bool
        or not isinstance(key, str)
        or len(key) > 1024
        or any(not 33 <= ord(c) <= 126 for c in key)
        or (clear and key)
    ):
        raise ApiError(422, "invalid_ai_settings", "Model hoặc khóa API không hợp lệ.")
    reuse = data.get("useChatbotKey", False)
    if type(reuse) is not bool or reuse and (provider != "marketing" or clear or key):
        raise ApiError(
            422,
            "invalid_ai_settings",
            "Chỉ dùng lại khóa chatbot cho Marketing, không kết hợp thay/xóa khóa.",
        )
    previous = effective(provider)
    selected_key = (
        effective("chatbot")["key"] if reuse else "" if clear else (key or previous["key"])
    )
    if data["enabled"] and (not model or not selected_key):
        raise ApiError(
            422, "ai_provider_required", "Nhập model và API key trước khi bật tính năng AI."
        )
    encrypted = cipher().encrypt(selected_key.encode()).decode("ascii") if selected_key else None
    db.session.execute(
        insert(AIProviderSettings)
        .values(
            id=provider,
            enabled=False,
            model="",
            daily_limit=30 if provider == "chatbot" else 20,
            version=1,
        )
        .on_conflict_do_nothing(index_elements=[AIProviderSettings.id])
    )
    row = db.session.scalar(
        select(AIProviderSettings)
        .where(AIProviderSettings.id == provider)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    expected = 1 if data["version"] == 0 else data["version"]
    if row.version != expected or (
        data["version"] == 0
        and (row.model or row.key_ciphertext or row.enabled or row.version != 1)
    ):
        raise ApiError(409, "ai_settings_conflict", "Cấu hình đã thay đổi. Tải lại trước khi lưu.")
    row.enabled, row.model, row.daily_limit = data["enabled"], model, data["dailyLimit"]
    row.key_ciphertext, row.version = encrypted, row.version + 1
    audit(
        "ai.settings.updated",
        "ai_provider",
        provider,
        {
            "enabled": row.enabled,
            "model": model,
            "dailyLimit": row.daily_limit,
            "keyChanged": bool(key or clear or reuse),
            "version": row.version,
        },
    )
    db.session.flush()
    return summary(provider)
