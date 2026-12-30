from datetime import datetime, timedelta, timezone
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .models import AuditLog, Notification
from .rate_limiter import can_send, record_send


def log_state_change(
    db: Session,
    notification: Notification,
    actor: str,
    previous_status: str | None,
    new_status: str,
    note: str = "",
):
    now = datetime.now(timezone.utc)
    notification.status = new_status
    notification.updated_at = now
    db.add(
        AuditLog(
            notification_id=notification.id,
            actor=actor,
            changed_at=now,
            previous_status=previous_status,
            new_status=new_status,
            note=note,
        )
    )


def send_via_provider(notification: Notification) -> None:
    # Mock provider: fails if recipient contains "fail" so retries/dead-letter can be tested
    if "fail" in notification.recipient.lower():
        raise RuntimeError(f"Simulated {notification.channel} timeout")


def process_pending_jobs(db: Session, actor: str = "worker") -> dict:
    now = datetime.now(timezone.utc)
    jobs = (
        db.query(Notification)
        .filter(
            Notification.status.in_(["queued", "failed"]),
            or_(Notification.next_retry_at.is_(None), Notification.next_retry_at <= now),
        )
        .order_by(Notification.created_at.asc())
        .limit(20)
        .all()
    )

    stats = {"processed": 0, "sent": 0, "retried": 0, "dead_letter": 0, "rate_limited": 0}

    for job in jobs:
        if not can_send(db, job.channel):
            stats["rate_limited"] += 1
            continue

        old_status = job.status
        log_state_change(db, job, actor, old_status, "processing", "Picked up by worker")
        job.attempts += 1
        db.commit()

        try:
            send_via_provider(job)
            record_send(db, job.channel)
            job.last_error = None
            job.next_retry_at = None
            log_state_change(db, job, actor, "processing", "sent", f"Sent via {job.channel}")
            stats["sent"] += 1
        except Exception as err:
            job.last_error = str(err)
            if job.attempts >= job.max_attempts:
                job.next_retry_at = None
                log_state_change(
                    db,
                    job,
                    actor,
                    "processing",
                    "dead_letter",
                    f"Reached max attempts ({job.max_attempts}): {err}",
                )
                stats["dead_letter"] += 1
            else:
                delay = 2 ** job.attempts
                job.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
                log_state_change(
                    db,
                    job,
                    actor,
                    "processing",
                    "failed",
                    f"Retrying in {delay}s: {err}",
                )
                stats["retried"] += 1

        stats["processed"] += 1
        db.commit()

    return stats