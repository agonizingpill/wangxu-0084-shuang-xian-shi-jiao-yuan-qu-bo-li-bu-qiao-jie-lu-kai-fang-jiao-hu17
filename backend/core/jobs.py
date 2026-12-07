from fastapi import APIRouter, Depends
from psycopg.types.json import Jsonb

from core.access import allow
from core.db import transaction
from core.errors import DomainError

router = APIRouter(tags=["Worker"])
JOB_FIELDS = "id, kind, status, result, error, created_at, completed_at, invalidated_at, invalid_reason"


def enqueue(conn, kind: str, payload: dict, dedupe_key: str | None = None) -> dict:
    if dedupe_key is None:
        return conn.execute(
            "INSERT INTO jobs (kind,payload) VALUES (%s,%s) RETURNING id, kind, status",
            (kind, Jsonb(payload)),
        ).fetchone()
    # A retried report reuses the row already recorded for this check and field
    # reading.  An interrupted/failed (but still valid) job is put back on the
    # queue in place; a succeeded one is returned as-is.  No duplicate row.
    return conn.execute(
        """
        INSERT INTO jobs (kind,payload,dedupe_key) VALUES (%s,%s,%s)
        ON CONFLICT (dedupe_key) DO UPDATE SET
            status=CASE WHEN jobs.status='failed' AND jobs.invalidated_at IS NULL
                        THEN 'queued' ELSE jobs.status END,
            error=CASE WHEN jobs.status='failed' AND jobs.invalidated_at IS NULL
                       THEN NULL ELSE jobs.error END,
            completed_at=CASE WHEN jobs.status='failed' AND jobs.invalidated_at IS NULL
                              THEN NULL ELSE jobs.completed_at END
        RETURNING id, kind, status
        """, (kind, Jsonb(payload), dedupe_key),
    ).fetchone()


@router.get("/jobs/{job_id}")
def detail(job_id: int, _user=Depends(allow())):
    with transaction() as conn:
        row = conn.execute(
            f"SELECT {JOB_FIELDS} FROM jobs WHERE id=%s", (job_id,)
        ).fetchone()
    if row is None:
        raise DomainError(404, "Job not found")
    return row
