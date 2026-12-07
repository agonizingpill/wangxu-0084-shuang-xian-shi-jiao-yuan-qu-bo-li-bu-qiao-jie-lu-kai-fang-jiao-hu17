"""Retain failed and passing physical wiped-surface rechecks."""
from core.errors import DomainError
from domain.span_registry import editable, latest_window


def record(conn, code, proof, actor):
    check = editable(conn, code)
    window = latest_window(conn, code)
    prior = latest(conn, code)
    if not window or proof.wiped_at < window["observed_at"]:
        raise DomainError(409, "A wipe pass must follow a recorded climate observation")
    if not check["interval_start"] <= proof.wiped_at < proof.checked_at < check["interval_end"]:
        raise DomainError(409, "Physical wipe and recheck must occur during the handoff window")
    if (proof.checked_at - proof.wiped_at).total_seconds() < 480:
        raise DomainError(409, "Inspect the wiped panels after eight full minutes")
    if prior and proof.wiped_at < prior["checked_at"]:
        raise DomainError(409, "A new wipe must follow the last dry check")
    return conn.execute(
        """
        INSERT INTO wiped_panels(check_code,cloth_card,wiped_at,checked_at,water_marks,wiped_by)
        VALUES(%s,%s,%s,%s,%s,%s) RETURNING *
        """, (code, proof.cloth_card, proof.wiped_at, proof.checked_at, proof.water_marks, actor),
    ).fetchone()


def latest(conn, code):
    return conn.execute("SELECT * FROM wiped_panels WHERE check_code=%s ORDER BY id DESC LIMIT 1", (code,)).fetchone()


def cleared(conn, code):
    proof = latest(conn, code)
    if not proof or proof["water_marks"] != 0:
        raise DomainError(409, "The latest wiped-panel recheck still needs a confirmed dry surface")
    return proof
