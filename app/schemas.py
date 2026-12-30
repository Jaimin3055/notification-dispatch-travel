from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

ChannelType = Literal["email", "sms", "whatsapp"]
StatusType = Literal["queued", "processing", "sent", "failed", "dead_letter"]


class TemplateCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    channel: ChannelType
    subject: Optional[str] = Field(None, max_length=200)
    body: str = Field(..., min_length=1)


class TemplateOut(BaseModel):
    id: int
    name: str
    channel: str
    subject: Optional[str]
    body: str
    created_at: datetime

    class Config:
        from_attributes = True


class NotificationCreate(BaseModel):
    channel: ChannelType
    recipient: str = Field(..., min_length=3, max_length=255)
    template_id: int
    payload: Dict[str, Any] = Field(default_factory=dict)
    max_attempts: int = Field(default=3, ge=1, le=10)


class AuditLogOut(BaseModel):
    id: int
    notification_id: int
    actor: str
    changed_at: datetime
    previous_status: Optional[str]
    new_status: str
    note: Optional[str]

    class Config:
        from_attributes = True


class NotificationOut(BaseModel):
    id: int
    channel: str
    recipient: str
    template_id: int
    rendered_subject: Optional[str]
    rendered_body: str
    status: str
    attempts: int
    max_attempts: int
    next_retry_at: Optional[datetime]
    last_error: Optional[str]
    created_by: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class NotificationDetailOut(NotificationOut):
    audit_logs: List[AuditLogOut] = []


class PaginatedNotifications(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[NotificationOut]


class StatusSummary(BaseModel):
    counts: Dict[str, int]
    total: int
    rate_limits_per_minute: Dict[str, int]