import json
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from .auth import verify_api_key
from .database import get_db
from .models import Notification, Template
from .rate_limiter import CHANNEL_RATE_LIMITS
from .schemas import (
    NotificationCreate,
    NotificationDetailOut,
    NotificationOut,
    PaginatedNotifications,
    StatusSummary,
    TemplateCreate,
    TemplateOut,
)
from .worker import log_state_change, process_pending_jobs

app = FastAPI(
    title="Notification Dispatch Service - Travel",
    description="API for sending Email, SMS, and WhatsApp notifications using templates, retries, rate limits, and audit logs.",
    version="1.0.0",
)


# Keep error responses consistent across all endpoints
@app.exception_handler(HTTPException)
async def handle_http_error(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.status_code,
                "message": exc.detail,
                "path": str(request.url.path),
            }
        },
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": {
                "code": 422,
                "message": "Validation error",
                "details": exc.errors(),
                "path": str(request.url.path),
            }
        },
    )


@app.get("/", tags=["Health"])
def health_check():
    return {"status": "ok", "service": "Notification Dispatch Service - Travel"}


@app.post("/templates", response_model=TemplateOut, status_code=status.HTTP_201_CREATED, tags=["Templates"])
def create_template(
    data: TemplateCreate,
    db: Session = Depends(get_db),
    actor: str = Depends(verify_api_key),
):
    existing = db.query(Template).filter(Template.name == data.name).first()
    if existing:
        raise HTTPException(status_code=409, detail="Template with this name already exists")

    new_template = Template(
        name=data.name,
        channel=data.channel,
        subject=data.subject,
        body=data.body,
    )
    db.add(new_template)
    db.commit()
    db.refresh(new_template)
    return new_template


@app.get("/templates", response_model=list[TemplateOut], tags=["Templates"])
def list_templates(
    db: Session = Depends(get_db),
    actor: str = Depends(verify_api_key),
):
    return db.query(Template).order_by(Template.created_at.desc()).all()


def fill_template(text: Optional[str], payload: dict) -> Optional[str]:
    if text is None:
        return None
    try:
        return text.format(**payload)
    except KeyError as err:
        raise HTTPException(status_code=400, detail=f"Missing template field: {err}")


@app.post("/notifications", response_model=NotificationOut, status_code=status.HTTP_201_CREATED, tags=["Notifications"])
def enqueue_notification(
    data: NotificationCreate,
    db: Session = Depends(get_db),
    actor: str = Depends(verify_api_key),
):
    template = db.query(Template).filter(Template.id == data.template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    if template.channel != data.channel:
        raise HTTPException(
            status_code=400,
            detail=f"Template is for '{template.channel}', not '{data.channel}'",
        )

    subject = fill_template(template.subject, data.payload)
    body = fill_template(template.body, data.payload)

    notification = Notification(
        channel=data.channel,
        recipient=data.recipient,
        template_id=template.id,
        payload_json=json.dumps(data.payload),
        rendered_subject=subject,
        rendered_body=body,
        status="queued",
        attempts=0,
        max_attempts=data.max_attempts,
        created_by=actor,
    )
    db.add(notification)
    db.flush()  # get notification.id before writing audit log

    log_state_change(
        db=db,
        notification=notification,
        actor=actor,
        previous_status=None,
        new_status="queued",
        note="Queued via API",
    )
    db.commit()
    db.refresh(notification)
    return notification


@app.get("/notifications", response_model=PaginatedNotifications, tags=["Notifications"])
def list_notifications(
    status_filter: Optional[str] = Query(None, alias="status"),
    channel: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: str = Depends(verify_api_key),
):
    query = db.query(Notification)

    if status_filter:
        query = query.filter(Notification.status == status_filter)
    if channel:
        query = query.filter(Notification.channel == channel)

    total = query.count()
    offset = (page - 1) * page_size
    items = (
        query.order_by(Notification.created_at.desc())
        .offset(offset)
        .limit(page_size)
        .all()
    )

    return PaginatedNotifications(
        total=total,
        page=page,
        page_size=page_size,
        items=items,
    )


@app.get("/notifications/{notification_id}", response_model=NotificationDetailOut, tags=["Notifications"])
def get_notification_detail(
    notification_id: int,
    db: Session = Depends(get_db),
    actor: str = Depends(verify_api_key),
):
    notification = db.query(Notification).filter(Notification.id == notification_id).first()
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")
    return notification


@app.post("/notifications/{notification_id}/requeue", response_model=NotificationOut, tags=["Dead-Letter Handling"])
def requeue_dead_letter(
    notification_id: int,
    db: Session = Depends(get_db),
    actor: str = Depends(verify_api_key),
):
    notification = db.query(Notification).filter(Notification.id == notification_id).first()
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")

    if notification.status != "dead_letter":
        raise HTTPException(
            status_code=400,
            detail="Only notifications in 'dead_letter' status can be requeued",
        )

    old_status = notification.status
    notification.attempts = 0
    notification.next_retry_at = None
    notification.last_error = None

    log_state_change(
        db=db,
        notification=notification,
        actor=actor,
        previous_status=old_status,
        new_status="queued",
        note="Requeued from dead_letter",
    )
    db.commit()
    db.refresh(notification)
    return notification


@app.get("/status/summary", response_model=StatusSummary, tags=["Status"])
def status_summary(
    db: Session = Depends(get_db),
    actor: str = Depends(verify_api_key),
):
    rows = (
        db.query(Notification.status, func.count(Notification.id))
        .group_by(Notification.status)
        .all()
    )
    counts = {row_status: count for row_status, count in rows}

    return StatusSummary(
        counts=counts,
        total=sum(counts.values()),
        rate_limits_per_minute=CHANNEL_RATE_LIMITS,
    )


@app.post("/worker/run", tags=["Worker"])
def run_worker_once(
    db: Session = Depends(get_db),
    actor: str = Depends(verify_api_key),
):
    stats = process_pending_jobs(db, actor=f"worker_via_{actor}")
    return {"message": "Worker cycle completed", "stats": stats}