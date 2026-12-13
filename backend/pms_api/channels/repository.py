"""Durable revision receipts and acknowledgement scheduling."""

from sqlalchemy import select

from .models import ChannelRevision


class SQLAlchemyRevisionRepository:
    def __init__(self, session):
        self.session = session

    def has_revision(self, tenant_id, revision_id):
        return (
            self.session.scalar(
                select(ChannelRevision.id).where(
                    ChannelRevision.tenant_id == tenant_id,
                    ChannelRevision.revision_id == revision_id,
                )
            )
            is not None
        )

    def enqueue_ack(self, tenant_id, actor_id, revision_id):
        from .service import queue_job

        return queue_job(
            tenant_id, actor_id, "ack_revision", {"revisionId": revision_id}, "ack:" + revision_id
        )
