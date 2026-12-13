"""Central provider configuration; credentials never leave server-side code."""

from cryptography.fernet import Fernet, InvalidToken

from common import ApiError
from pms_api.core_models import AIProviderSettings
from pms_api.extensions import db
from pms_api.ports import runtime


def cipher():
    try:
        key = runtime().config.get("AI_SETTINGS_ENCRYPTION_KEY", "")
        return Fernet(key.encode("ascii"))
    except ValueError, TypeError, UnicodeError, AttributeError:
        raise ApiError(
            503, "ai_storage_unavailable", "Chưa cấu hình khóa mã hóa AI trên máy chủ."
        ) from None


def storage_ready():
    try:
        cipher()
        return True
    except ApiError:
        return False


def effective(provider="chatbot"):
    if provider not in {"chatbot", "marketing"}:
        raise ValueError("Unknown AI provider configuration")
    config = runtime().config
    row = db.session.get(AIProviderSettings, provider)
    prefix = "OPENAI_CHAT" if provider == "chatbot" else "MARKETING_AI"
    key = config.get("OPENAI_API_KEY" if provider == "chatbot" else "MARKETING_AI_API_KEY", "")
    model = config.get(prefix + "_MODEL", "")
    enabled, limit, storage_error = (
        True,
        config.get(prefix + "_DAILY_LIMIT", 30 if provider == "chatbot" else 20),
        False,
    )
    if row:
        key, model, enabled, limit = "", row.model, row.enabled, row.daily_limit
        if row.key_ciphertext:
            try:
                key = cipher().decrypt(row.key_ciphertext.encode("ascii")).decode("utf-8")
            except ApiError, InvalidToken, ValueError, UnicodeError:
                storage_error = True
    return {
        "key": key,
        "model": model,
        "enabled": bool(
            enabled
            and config.get(
                "CHATBOT_ENABLED" if provider == "chatbot" else "MARKETING_ENABLED", True
            )
        ),
        "dailyLimit": limit,
        "storageError": storage_error,
    }
