"""Background job framework (gap analysis 4.8 background_jobs, 5.9).

Jobs are rows in background_jobs: queued -> running -> succeeded | failed (retried
with exponential backoff) -> dead_letter after max_retries. A worker claims due
jobs (SQL Server: UPDLOCK, READPAST), runs the registered handler and records
only an error CODE (never message text, which could contain PHI).

Periodic work (outbox publishing, notification dispatch, token purge, retention
evaluation) is enqueued with a dedupe key per time slot, so several workers or
schedulers never duplicate it.
"""

from __future__ import annotations

import json
import socket
from collections.abc import Callable
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models._common import as_utc, utcnow
from app.models.messaging import BackgroundJob

Handler = Callable[[Callable[[], Session], dict], dict]
HANDLERS: dict[str, Handler] = {}


def handler(job_type: str):
    def register(fn: Handler) -> Handler:
        HANDLERS[job_type] = fn
        return fn

    return register


def enqueue(session: Session, job_type: str, *, payload: dict | None = None, dedupe_key: str | None = None,
            run_after=None, max_retries: int = 5, correlation_id: str | None = None) -> BackgroundJob | None:
    job = BackgroundJob(
        id=uuid4(), job_type=job_type, state="queued", retry_count=0, max_retries=max_retries,
        run_after=run_after or utcnow(), dedupe_key=dedupe_key, correlation_id=correlation_id,
        payload_json=json.dumps(payload or {}),
    )
    try:
        with session.begin_nested():
            session.add(job)
            session.flush()
    except IntegrityError:
        return None
    return job


def claim_background_job(session: Session, job_id, worker: str) -> bool:
    """Atomic claim (audit D-14): exactly one worker moves the job to "running"."""
    claimed = session.execute(
        update(BackgroundJob)
        .where(BackgroundJob.id == job_id, BackgroundJob.state.in_(("queued", "failed")))
        .values(state="running", locked_by=worker, started_at=utcnow())
        .execution_options(synchronize_session=False)
    ).rowcount
    session.commit()
    return claimed == 1


def run_due(session_factory: Callable[[], Session], *, limit: int = 20, worker: str | None = None) -> dict:
    worker = worker or socket.gethostname()[:80]
    stats = {"succeeded": 0, "failed": 0, "dead_letter": 0}
    now = utcnow()
    with session_factory() as session:
        statement = select(BackgroundJob.id).where(BackgroundJob.state.in_(("queued", "failed"))).order_by(BackgroundJob.run_after).limit(limit)
        if session.get_bind().dialect.name == "mssql":
            statement = statement.with_hint(BackgroundJob, "WITH (UPDLOCK, READPAST, ROWLOCK)")
        ids = [i for i in session.scalars(statement) if as_utc(session.get(BackgroundJob, i).run_after) <= now]
    for job_id in ids:
        with session_factory() as session:
            if not claim_background_job(session, job_id, worker):
                continue
            job = session.get(BackgroundJob, job_id, populate_existing=True)
            fn = HANDLERS.get(job.job_type)
            try:
                if fn is None:
                    raise LookupError("UNKNOWN_JOB_TYPE")
                fn(session_factory, json.loads(job.payload_json or "{}"))
                job.state, job.finished_at, job.last_error_code = "succeeded", utcnow(), None
                stats["succeeded"] += 1
            except Exception as exc:
                job.last_error_code = (str(exc) if isinstance(exc, LookupError) else type(exc).__name__)[:60]
                job.retry_count += 1
                if job.retry_count > job.max_retries:
                    job.state = "dead_letter"
                    stats["dead_letter"] += 1
                else:
                    job.state = "failed"
                    job.run_after = utcnow() + timedelta(seconds=30 * 2 ** (job.retry_count - 1))
                    stats["failed"] += 1
            session.commit()
    return stats


# ---------------------------------------------------------------- built-in handlers


@handler("outbox.publish")
def _publish(session_factory, payload):
    from app.integrations.notification_channels import get_channel_gateway
    from app.services.event_pipeline import NotificationConsumer, publish_batch

    return publish_batch(session_factory, [NotificationConsumer(get_channel_gateway())])


@handler("notifications.dispatch")
def _dispatch(session_factory, payload):
    from app.integrations.notification_channels import get_channel_gateway
    from app.services.event_pipeline import dispatch_due

    return dispatch_due(session_factory, get_channel_gateway())


@handler("tokens.purge")
def _purge(session_factory, payload):
    from app.models.identity import RevokedAccessToken

    with session_factory() as session:
        session.execute(delete(RevokedAccessToken).where(RevokedAccessToken.expires_at < utcnow()))
        session.commit()
    return {}


@handler("retention.evaluate")
def _retention(session_factory, payload):
    from app.services.compliance_service import evaluate_retention

    with session_factory() as session:
        return evaluate_retention(session)


def reclaim_stale_running(session_factory: Callable[[], Session], *, older_than_seconds: int, limit: int = 200) -> int:
    """Jobs left "running" by a crashed worker are failed and retried with backoff (audit D-15)."""
    cutoff = utcnow() - timedelta(seconds=older_than_seconds)
    reclaimed = 0
    with session_factory() as session:
        stale = [
            job for job in session.scalars(select(BackgroundJob).where(BackgroundJob.state == "running").limit(limit))
            if job.started_at is not None and as_utc(job.started_at) < cutoff
        ]
        for job in stale:
            dead = job.retry_count + 1 > job.max_retries
            reclaimed += session.execute(
                update(BackgroundJob)
                .where(BackgroundJob.id == job.id, BackgroundJob.state == "running", BackgroundJob.started_at == job.started_at)
                .values(state="dead_letter" if dead else "failed", retry_count=job.retry_count + 1,
                        run_after=utcnow(), last_error_code="STALE_RUNNING_RECLAIMED", locked_by=None)
                .execution_options(synchronize_session=False)
            ).rowcount
        session.commit()
    return reclaimed


@handler("jobs.reclaim_stale")
def _reclaim(session_factory, payload):
    from app.core.config import get_settings
    from app.services.event_pipeline import reclaim_stale_sending

    seconds = get_settings().stale_job_seconds
    return {
        "notifications": reclaim_stale_sending(session_factory, older_than_seconds=seconds),
        "jobs": reclaim_stale_running(session_factory, older_than_seconds=seconds),
    }


def schedule_periodic(session: Session, *, slot_seconds: int = 60) -> int:
    slot = int(utcnow().timestamp() // slot_seconds)
    count = 0
    for job_type in ("outbox.publish", "notifications.dispatch", "jobs.reclaim_stale"):
        if enqueue(session, job_type, dedupe_key=f"{job_type}:{slot}") is not None:
            count += 1
    session.commit()
    return count
