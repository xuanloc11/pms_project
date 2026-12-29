"""Construct independent application adapters without database or network IO."""

from types import SimpleNamespace

from .bookings.repository import SQLAlchemyReservationRepository
from .channels.factory import ChannelAdapterFactory
from .channels.repository import SQLAlchemyRevisionRepository
from .events import EventBus
from .extensions import db
from .ports import runtime
from .pricing.repository import SQLAlchemyPricingRepository


def compose_services():
    events = EventBus()
    events.subscribe(notify_audit)
    events.subscribe(enqueue_channel_audit)
    return SimpleNamespace(
        events=events,
        channels=ChannelAdapterFactory(),
        reservations=SQLAlchemyReservationRepository(db.session),
        pricing=SQLAlchemyPricingRepository(db.session),
        revisions=SQLAlchemyRevisionRepository(db.session),
    )


def notify_audit(entry):
    """Resolve lazily so composing an app does not import application handlers."""
    from .notifications_application import emit_audit

    emit_audit(entry)


def enqueue_channel_audit(entry):
    """System audits have no hotel inventory to synchronize."""
    if entry.tenant_id:
        from .channels.service import enqueue_audit

        enqueue_audit(entry)


def channel_adapter(environment, api_key, provider="channex"):
    return runtime().channels.create(provider, environment, api_key)
