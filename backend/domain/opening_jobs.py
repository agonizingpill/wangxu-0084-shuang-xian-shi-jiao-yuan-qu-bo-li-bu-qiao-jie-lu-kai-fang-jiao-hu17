"""Compute conditional risk and seal a low-risk, physically confirmed handoff."""
from core.errors import DomainError
from core.jobs import enqueue
from domain.access_heads import passable
from domain.span_registry import editable, latest_window
from domain.transition_model import archive, digest, fit
from domain.wipe_windows import cleared


def submit(conn, code):
    editable(conn, code)
    sample = latest_window(conn, code)
    if not sample:
        raise DomainError(409, "Record environmental field observations before transition modeling")
    return enqueue(conn, "evaluate_panel_dew", {"check": code, "sample": sample["id"]})


def evaluate(conn, code, sample_id):
    check = editable(conn, code)
    sample = latest_window(conn, code)
    if sample["id"] != sample_id:
        raise DomainError(409, "Newer field reading supersedes the queued transition")
    return {"check": code, "sample": sample_id, **fit(archive(conn, check["span"]), sample)}


def sign(conn, code, proof, actor):
    window = editable(conn, code)
    wipe = cleared(conn, code)
    heads = passable(conn, wipe)
    if wipe["wiped_by"] == actor:
        raise DomainError(409, "Opening requires a supervisor distinct from the wiping operator")
    sample = latest_window(conn, code)
    if not sample or sample["observed_at"] < wipe["checked_at"]:
        raise DomainError(409, "Take a fresh environmental reading after the physical dry recheck")
    task = conn.execute("SELECT kind,status,result FROM jobs WHERE id=%s", (proof.job_id,)).fetchone()
    if not task or task["kind"] != "evaluate_panel_dew" or task["status"] != "succeeded":
        raise DomainError(409, "A completed transition risk report is needed")
    result = task["result"]
    if (result["check"], result["sample"], result["finding"]) != (code, sample["id"], "monitor"):
        raise DomainError(409, "Current field data failed the condensation risk requirement")
    if result["archive_sha256"] != digest(archive(conn, window["span"])):
        raise DomainError(409, "Span transition archive changed after prediction")
    return conn.execute(
        """
        INSERT INTO span_openings(check_code,model_job,wipe,east_check,west_check,handoff_ref,signed_by)
        VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """, (code, proof.job_id, wipe["id"], heads["east"]["id"], heads["west"]["id"], proof.handoff_ref, actor),
    ).fetchone()


def report(conn, code):
    return conn.execute("SELECT * FROM span_openings WHERE check_code=%s", (code,)).fetchone()
