"""P1 operations (gap analysis 5.9).

GET  /analytics/latency                 p50/p95/p99 per route template (this worker)
GET  /ops/metrics                       Prometheus text format
GET  /ops/queues                        outbox, notification and background-job state (retries, dead letters)
GET  /ops/dead-letters                  this provider's dead-lettered notifications
POST /ops/notifications/{id}/requeue    one more attempt for a dead-lettered notification
GET  /ops/audit-chain/verify            tamper-evidence check of this provider's audit chain
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select

from app.api.dependencies import CurrentProvider, DatabaseSession
from app.core.metrics import recorder
from app.models.guards import verify_chain
from app.models.messaging import BackgroundJob, NotificationJob, OutboxEvent
from app.security.permission_deps import StaffWith
from app.services.audit_writer import write_audit
from app.services.event_pipeline import requeue_dead_letter

router = APIRouter(tags=["operations"])

# Permission-checked staff contexts (database-backed RBAC, app/security/permissions.py).
Can_audit_read = StaffWith("audit.read")
Can_ops_monitor = StaffWith("ops.monitor")


@router.get("/analytics/latency")
def latency(provider: CurrentProvider, staff: Can_ops_monitor) -> dict:
    return {"scope": "this_worker_process", "routes": recorder.summary()}


@router.get("/ops/metrics", response_class=PlainTextResponse)
def metrics(provider: CurrentProvider, staff: Can_ops_monitor) -> str:
    return recorder.prometheus()


@router.get("/ops/queues")
def queues(provider: CurrentProvider, staff: Can_ops_monitor, session: DatabaseSession) -> dict:
    pid = staff.provider_id
    outbox_pending = session.scalar(select(func.count()).select_from(OutboxEvent).where(OutboxEvent.provider_id == pid, OutboxEvent.published_at.is_(None))) or 0
    outbox_retrying = session.scalar(select(func.count()).select_from(OutboxEvent).where(
        OutboxEvent.provider_id == pid, OutboxEvent.published_at.is_(None), OutboxEvent.publish_attempts > 0)) or 0
    jobs = dict(session.execute(select(NotificationJob.status, func.count()).where(NotificationJob.provider_id == pid).group_by(NotificationJob.status)).all())
    background = dict(session.execute(select(BackgroundJob.state, func.count()).group_by(BackgroundJob.state)).all())
    alerts = []
    if jobs.get("dead_letter"):
        alerts.append({"code": "NOTIFICATION_DEAD_LETTERS", "count": jobs["dead_letter"]})
    if outbox_retrying:
        alerts.append({"code": "OUTBOX_PUBLISH_RETRYING", "count": outbox_retrying})
    if background.get("dead_letter"):
        alerts.append({"code": "BACKGROUND_JOB_DEAD_LETTERS", "count": background["dead_letter"]})
    return {"outbox": {"pending": outbox_pending, "retrying": outbox_retrying}, "notifications": jobs, "background_jobs": background, "alerts": alerts}


@router.get("/ops/dead-letters")
def dead_letters(provider: CurrentProvider, staff: Can_ops_monitor, session: DatabaseSession) -> list[dict]:
    rows = session.scalars(select(NotificationJob).where(NotificationJob.provider_id == staff.provider_id, NotificationJob.status == "dead_letter").order_by(NotificationJob.updated_at.desc()).limit(200))
    return [{"id": j.id, "channel": j.channel, "template_code": j.template_code, "attempts": j.attempts, "last_error_code": j.last_error_code} for j in rows]


@router.post("/ops/notifications/{job_id}/requeue")
def requeue(job_id: UUID, provider: CurrentProvider, staff: Can_ops_monitor, session: DatabaseSession) -> dict:
    job = session.get(NotificationJob, job_id)
    if job is None or job.provider_id != staff.provider_id or requeue_dead_letter(session, job_id) is None:
        raise HTTPException(status_code=404, detail={"code": "DEAD_LETTER_NOT_FOUND", "message": "No such dead-lettered notification."})
    write_audit(session, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
                action="notification.requeue", resource_type="notification_job", resource_id=job_id, outcome="success")
    session.commit()
    return {"id": job_id, "status": "retry"}


@router.get("/ops/audit-chain/verify")
def audit_chain(provider: CurrentProvider, staff: Can_audit_read, session: DatabaseSession) -> dict:
    return verify_chain(session, staff.provider_id)
