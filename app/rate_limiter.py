from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from .models import RateLimitEvent

CHANNEL_RATE_LIMITS = {
    "email": 10,
    "sms": 3,
    "whatsapp": 5,
}


def can_send(db: Session, channel: str) -> bool:
    limit = CHANNEL_RATE_LIMITS.get(channel, 5)
    window_start = datetime.now(timezone.utc) - timedelta(seconds=60)

    count = (
        db.query(RateLimitEvent)
        .filter(
            RateLimitEvent.channel == channel,
            RateLimitEvent.sent_at >= window_start,
        )
        .count()
    )
    return count < limit


def record_send(db: Session, channel: str) -> None:
    db.add(RateLimitEvent(channel=channel, sent_at=datetime.now(timezone.utc)))