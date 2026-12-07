"""Reserve a deck section and pin each environment reading to its handoff window."""
from core.errors import DomainError
from domain import probes


def span(conn, code, lock=False):
    query = "SELECT * FROM glass_spans WHERE code=%s" + (" FOR UPDATE" if lock else "")
    row = conn.execute(query, (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Glass span not found")
    return row


def schedule(conn, form, actor):
    span(conn, form.span, lock=True)
    conflict = conn.execute(
        """
        SELECT 1 FROM span_checks WHERE span=%s AND interval_start<%s AND interval_end>%s LIMIT 1
        """, (form.span, form.interval_end, form.interval_start),
    ).fetchone()
    if conflict:
        raise DomainError(409, "This span already has a check during that window")
    return conn.execute(
        """
        INSERT INTO span_checks(code,span,interval_start,interval_end,assigned_to)
        VALUES (%s,%s,%s,%s,%s) RETURNING *
        """, (form.code, form.span, form.interval_start, form.interval_end, actor),
    ).fetchone()


def get(conn, code, lock=False):
    query = "SELECT * FROM span_checks WHERE code=%s" + (" FOR UPDATE" if lock else "")
    check = conn.execute(query, (code,)).fetchone()
    if not check:
        raise DomainError(404, "Glass span handoff round not found")
    return check


def editable(conn, code):
    check = get(conn, code, lock=True)
    if conn.execute("SELECT 1 FROM span_openings WHERE check_code=%s", (code,)).fetchone():
        raise DomainError(409, "Signed handoff has sealed this span check")
    return check


def latest_window(conn, code):
    return conn.execute(
        "SELECT * FROM field_humidity_windows WHERE check_code=%s ORDER BY id DESC LIMIT 1", (code,),
    ).fetchone()


def register_window(conn, code, sample, actor):
    check = editable(conn, code)
    previous = latest_window(conn, code)
    if not check["interval_start"] <= sample.observed_at < check["interval_end"]:
        raise DomainError(409, "Climate observation is outside the span check interval")
    if previous and sample.observed_at <= previous["observed_at"]:
        raise DomainError(409, "Field recapture must be later than the previous sensor reading")
    probe = probes.for_reading(conn, check["span"], sample, actor)
    if probe["retired_at"] is not None:
        raise DomainError(
            409,
            "The probe version that recorded this reading has been retired; current risk uses the active probe only",
        )
    return conn.execute(
        """
        INSERT INTO field_humidity_windows(check_code,sensor_ref,observed_at,surface_c,ambient_c,dew_c,wind_mps,prior_wet,probe_ref,probe_version)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """, (code, sample.sensor_ref, sample.observed_at, sample.surface_c, sample.ambient_c,
              sample.dew_c, sample.wind_mps, sample.prior_wet, probe["ref"], probe["probe_version"]),
    ).fetchone()
