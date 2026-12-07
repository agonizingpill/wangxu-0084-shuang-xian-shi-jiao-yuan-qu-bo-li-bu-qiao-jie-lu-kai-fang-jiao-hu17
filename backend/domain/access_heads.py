"""Bind independent east and west passage observations to the physical wipe round."""
from core.errors import DomainError
from domain.span_registry import editable, span
from domain.wipe_windows import cleared


def attest(conn, code, form, actor):
    check = editable(conn, code)
    wipe = cleared(conn, code)
    markers = span(conn, check["span"])
    if form.wipe != wipe["id"] or form.marker != markers[f"{form.side.value}_marker"]:
        raise DomainError(409, "Gate observation must use this span's physical marker and current wipe ID")
    if not wipe["checked_at"] <= form.inspected_at < check["interval_end"]:
        raise DomainError(409, "Inspect both gate heads after the dry recheck within the same window")
    previous = next((row for row in current(conn, wipe) if row["side"] == form.side), None)
    if previous and previous["inspected_at"] >= form.inspected_at:
        raise DomainError(409, "A repeated gate observation must be newer than the prior head check")
    return conn.execute(
        """
        INSERT INTO gate_head_checks(wipe,side,marker,gate_state,inspected_at,head_ref,checked_by)
        VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """, (form.wipe, form.side, form.marker, form.gate_state, form.inspected_at, form.head_ref, actor),
    ).fetchone()


def current(conn, wipe):
    if not wipe:
        return []
    return conn.execute(
        "SELECT DISTINCT ON(side) * FROM gate_head_checks WHERE wipe=%s ORDER BY side,id DESC",
        (wipe["id"],),
    ).fetchall()


def passable(conn, wipe):
    heads = {row["side"]: row for row in current(conn, wipe)}
    if set(heads) != {"east", "west"} or any(row["gate_state"] != "clear" for row in heads.values()):
        raise DomainError(409, "Both physical gate heads must have a current clear observation")
    return heads
