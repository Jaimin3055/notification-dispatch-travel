from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from .database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Template(Base):
    __tablename__ = "templates"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False, index=True)
    channel = Column(String(20), nullable=False, index=True)  # email, sms, whatsapp
    subject = Column(String(200), nullable=True)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    channel = Column(String(20), nullable=False, index=True)  # email, sms, whatsapp
    recipient = Column(String(255), nullable=False, index=True)
    template_id = Column(Integer, ForeignKey("templates.id"), nullable=False)
    payload_json = Column(Text, nullable=False, default="{}")
    rendered_subject = Column(String(255), nullable=True)
    rendered_body = Column(Text, nullable=False)

    # Status: queued | processing | sent | failed | dead_letter
    status = Column(String(30), nullable=False, default="queued", index=True)
    attempts = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=3)
    next_retry_at = Column(DateTime(timezone=True), nullable=True, index=True)
    last_error = Column(Text, nullable=True)

    created_by = Column(String(100), nullable=False, default="api_client")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    template = relationship("Template")
    audit_logs = relationship(
        "AuditLog",
        back_populates="notification",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_notifications_status_next_retry", "status", "next_retry_at"),
        Index("ix_notifications_channel_status", "channel", "status"),
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    notification_id = Column(Integer, ForeignKey("notifications.id"), nullable=False, index=True)
    actor = Column(String(100), nullable=False)  # WHO did it
    changed_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)  # WHEN
    previous_status = Column(String(30), nullable=True)  # PREVIOUS VALUE
    new_status = Column(String(30), nullable=False)  # NEW VALUE
    note = Column(Text, nullable=True)

    notification = relationship("Notification", back_populates="audit_logs")


class RateLimitEvent(Base):
    __tablename__ = "rate_limit_events"

    id = Column(Integer, primary_key=True, index=True)
    channel = Column(String(20), nullable=False, index=True)
    sent_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    __table_args__ = (
        Index("ix_rate_limit_channel_sent_at", "channel", "sent_at"),
    )