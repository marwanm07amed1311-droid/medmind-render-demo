"""Worker entry point: python -m app.workers.run [--once] [--interval SECONDS]

Runs the same database-target guard as the API (APP_ENV=staging refuses unsafe targets),
enqueues the periodic jobs for the current slot and executes due background jobs.
"""

from __future__ import annotations

import argparse
import logging
import time

from app.core.config import get_settings
from app.core.db_target import ensure_safe_database_target


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args()
    ensure_safe_database_target(get_settings())

    from app.core.structured_logging import configure_structured_logging
    from app.db.session import SessionLocal
    from app.services.background_jobs import run_due, schedule_periodic

    configure_structured_logging()
    log = logging.getLogger("medmind.worker")
    while True:
        with SessionLocal() as session:
            schedule_periodic(session)
        stats = run_due(SessionLocal)
        log.info("worker_cycle", extra={"stats": stats})
        if args.once:
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
