"""Register the one-time humidity probe change and retire its predecessors."""
from datetime import datetime, timezone
from hashlib import sha256

from core.errors import DomainError

# A span may change probe hardware exactly once.  Readings captured with a
# retired probe are kept as evidence but are never comparable with the active
# probe, so risk fitting only ever looks at the active probe version.


def _probe_ref(span_code, version):
    """Build a Code-shaped probe reference for an implicitly declared probe."""
    digest = sha256(f"{span_code}\x00{version}".encode()).hexdigest()[:8]
    base = (f"PROBE-{span_code}-{version}")[:36]
    return f"{base}-{digest}"


def _span(conn, code, lock=False):
    query = "SELECT * FROM glass_spans WHERE code=%s" + (" FOR UPDATE" if lock else "")
    row = conn.execute(query, (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Glass span not found")
    return row


def active(conn, span_code):
    row = conn.execute(
        "SELECT * FROM probes WHERE span=%s AND retired_at IS NULL", (span_code,),
    ).fetchone()
    return row


def require_active(conn, span_code):
    row = active(conn, span_code)
    if row is None:
        raise DomainError(409, "No active humidity probe is registered for this glass span")
    return row


def inventory(conn, span_code):
    _span(conn, span_code)
    return conn.execute(
        "SELECT ref, span, probe_version, calibration_offset_c, registered_at, retired_at "
        "FROM probes WHERE span=%s ORDER BY registered_at, ref LIMIT 100",
        (span_code,),
    ).fetchall()


def switch(conn, span_code, form, actor):
    """Perform the single allowed probe change and invalidate old-probe reports."""
    _span(conn, span_code, lock=True)
    current = active(conn, span_code)
    prior = conn.execute(
        "SELECT * FROM probe_switches WHERE span=%s", (span_code,),
    ).fetchone()
    if prior is not None:
        # Retrying the same switch is safe; a second, different switch is not.
        if prior["to_ref"] == form.ref and prior["to_probe_version"] == form.version:
            return {
                "span": span_code, "from_ref": prior["from_ref"],
                "from_probe_version": prior["from_probe_version"],
                "to_ref": prior["to_ref"], "to_probe_version": prior["to_probe_version"],
                "switched_at": prior["switched_at"], "idempotent": True,
            }
        raise DomainError(409, "This span has already recorded its one probe switch")

    if form.version == current["probe_version"]:
        raise DomainError(409, "The replacement probe must use a new probe version")
    existing = conn.execute(
        "SELECT 1 FROM probes WHERE ref=%s OR (span=%s AND probe_version=%s)",
        (form.ref, span_code, form.version),
    ).fetchone()
    if existing:
        raise DomainError(409, "That probe reference or version is already registered")

    switched_at = form.switched_at or datetime.now(timezone.utc)
    if form.old_calibration_offset_c is not None:
        conn.execute(
            "UPDATE probes SET calibration_offset_c=%s WHERE ref=%s",
            (form.old_calibration_offset_c, current["ref"]),
        )
    conn.execute(
        "UPDATE probes SET retired_at=%s WHERE ref=%s", (switched_at, current["ref"]),
    )
    conn.execute(
        """
        INSERT INTO probes(ref, span, probe_version, calibration_offset_c, registered_at)
        VALUES(%s,%s,%s,%s,%s) RETURNING *
        """, (form.ref, span_code, form.version, form.calibration_offset_c, switched_at),
    )
    conn.execute(
        """
        INSERT INTO probe_switches(span, from_ref, from_probe_version, to_ref, to_probe_version, switched_at, recorded_by)
        VALUES(%s,%s,%s,%s,%s,%s,%s)
        """, (span_code, current["ref"], current["probe_version"], form.ref, form.version, switched_at, actor),
    )

    # Reports built from the old probe can no longer be used.  Queued work is
    # parked as failed immediately; already-succeeded results stay as evidence
    # but are flagged invalid and sign() refuses them.  Signed openings are not
    # touched: their probability and probe version are snapshotted at signing.
    reason = f"Probe {current['probe_version']} was replaced by {form.version}"
    conn.execute(
        """
        UPDATE jobs AS j
        SET invalidated_at=now(), invalid_reason=%s,
            status=CASE WHEN j.status='queued' THEN 'failed' ELSE j.status END,
            error=CASE WHEN j.status='queued' THEN %s ELSE j.error END,
            completed_at=CASE WHEN j.status='queued' THEN now() ELSE j.completed_at END
        FROM field_humidity_windows AS w
        WHERE j.kind='evaluate_panel_dew'
          AND j.invalidated_at IS NULL
          AND ((j.payload->>'sample')::bigint = w.id OR (j.result->>'sample')::bigint = w.id)
          AND w.probe_version = %s
          AND w.check_code IN (SELECT code FROM span_checks WHERE span=%s)
        """, (reason, reason, current["probe_version"], span_code),
    )
    return {
        "span": span_code, "from_ref": current["ref"],
        "from_probe_version": current["probe_version"],
        "to_ref": form.ref, "to_probe_version": form.version,
        "switched_at": switched_at, "idempotent": False,
    }


def for_reference(conn, span_code, sample, actor):
    """Bind a historical reference window to its probe.

    A reference that names a new probe version declares the one-time change;
    without a version it belongs to the active probe (legacy archive by default).
    Back-filling a retired probe is refused because older readings are not
    comparable with the current probe.
    """
    version = getattr(sample, "probe_version", None)
    if version is None:
        return require_active(conn, span_code)
    found = conn.execute(
        "SELECT * FROM probes WHERE span=%s AND probe_version=%s", (span_code, version),
    ).fetchone()
    if found is not None:
        if found["retired_at"] is not None:
            raise DomainError(
                409, "Reference history belongs to the probe that recorded it and cannot be back-filled")
        return found
    if conn.execute("SELECT 1 FROM probe_switches WHERE span=%s", (span_code,)).fetchone():
        raise DomainError(409, "This span has already recorded its one probe switch")
    from .contracts import ProbeSwitchInput
    form = ProbeSwitchInput(ref=_probe_ref(span_code, version), version=version)
    switch(conn, span_code, form, actor)
    return conn.execute(
        "SELECT * FROM probes WHERE span=%s AND probe_version=%s", (span_code, version),
    ).fetchone()


def for_reading(conn, span_code, sample, actor):
    """Bind a field reading to its probe.

    A reading that names a new probe version declares the one-time change;
    a reading that names no version belongs to the currently active probe
    (or to a probe whose reference matches its sensor_ref).
    """
    version = getattr(sample, "probe_version", None)
    if version is None:
        registered = conn.execute(
            "SELECT * FROM probes WHERE ref=%s AND span=%s", (sample.sensor_ref, span_code),
        ).fetchone()
        if registered is not None:
            if registered["retired_at"] is not None:
                raise DomainError(409, "Readings from a retired probe cannot enter the current handoff")
            return registered
        return require_active(conn, span_code)
    found = conn.execute(
        "SELECT * FROM probes WHERE span=%s AND probe_version=%s", (span_code, version),
    ).fetchone()
    if found is not None:
        if found["retired_at"] is not None:
            raise DomainError(
                409, "The probe version that recorded this reading has been retired; "
                     "current risk uses the active probe only")
        return found
    # An unregistered version on a field reading is the one-time switch.  The
    # reading's sensor_ref becomes the new probe's reference.
    if conn.execute("SELECT 1 FROM probe_switches WHERE span=%s", (span_code,)).fetchone():
        raise DomainError(409, "This span has already recorded its one probe switch")
    from .contracts import ProbeSwitchInput
    form = ProbeSwitchInput(ref=sample.sensor_ref, version=version)
    switch(conn, span_code, form, actor)
    return conn.execute(
        "SELECT * FROM probes WHERE span=%s AND probe_version=%s", (span_code, version),
    ).fetchone()
