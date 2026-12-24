"""Chatbot reads use the existing tenant role and subscription permissions."""

from ..security import ROLE_ACTIONS
from ..subscriptions import ACTION_FEATURES
from .tools import TOOL_REGISTRY


def allowed(action, role, features):
    feature = ACTION_FEATURES.get(action)
    return (role == "HOTEL_OWNER" or action in ROLE_ACTIONS.get(role, set())) and (
        not feature or bool(features.get(feature, True))
    )


def tools_for(role, features):
    return [
        name for name, tool in TOOL_REGISTRY.items() if allowed(tool["permission"], role, features)
    ]


def data_access(role, features):
    return {
        key: allowed(action, role, features)
        for key, action in {
            "rooms": "rooms.view",
            "reservations": "reservations.view",
            "housekeeping": "housekeeping.view",
            "payments": "cashbook.view",
            "reports": "reports.view",
            "settings": "settings.view",
            "users": "users.view",
        }.items()
    }
