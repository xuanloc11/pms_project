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
    return SimpleNamespace(
        events=EventBus(),
        channels=ChannelAdapterFactory(),
        reservations=SQLAlchemyReservationRepository(db.session),
        pricing=SQLAlchemyPricingRepository(db.session),
        revisions=SQLAlchemyRevisionRepository(db.session),
    )


def channel_adapter(environment, api_key, provider="channex"):
    return runtime().channels.create(provider, environment, api_key)
