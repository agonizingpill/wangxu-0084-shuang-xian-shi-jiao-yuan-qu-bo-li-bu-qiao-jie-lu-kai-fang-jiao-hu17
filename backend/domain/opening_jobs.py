"""Compute conditional risk and seal a low-risk, physically confirmed handoff."""
from psycopg.types.json import Jsonb

from core.errors import DomainError
from core.jobs import enqueue
from domain.access_heads import passable
from domain.probes import require_active
from domain.span_registry import editable, latest_window
from domain.transition_model import archive, digest, fit
from domain.wipe_windows import cleared


def submit(conn, code):
    editable(conn, code)
    sample = latest_window(conn, code)
    if not sample:
        raise DomainError(409, "Record environmental field observations before transition modeling")
    probe = require_active(conn, _span_of(conn, code))
    _require_current_probe(sample, probe)
    # Retries of the same report must not append a second job: the check and
    # its latest field reading identify exactly one evaluation.
    return enqueue(
        conn, "evaluate_panel_dew",
        {"check": code, "sample": sample["id"], "probe_version": sample["probe_version"]},
        dedupe_key=f"evaluate_panel_dew:{code}:{sample['id']}:{sample['probe_version']}",
    )


def _span_of(conn, code):
    row = conn.execute("SELECT span FROM span_checks WHERE code=%s", (code,)).fetchone()
    if not row:
        raise DomainError(404, "Glass span handoff round not found")
    return row["span"]


def _require_current_probe(sample, probe):
    if sample["probe_version"] != probe["probe_version"]:
        raise DomainError(
            409,
            "The latest field reading came from a retired probe; record a reading with the active probe "
            "before evaluating current risk",
        )


def evaluate(conn, code, sample_id, probe_version=None):
    check = editable(conn, code)
    sample = latest_window(conn, code)
    if sample["id"] != sample_id:
        raise DomainError(409, "Newer field reading supersedes the queued transition")
    probe = require_active(conn, check["span"])
    _require_current_probe(sample, probe)
    if probe_version is not None and probe["probe_version"] != probe_version:
        raise DomainError(409, "The queued transition belongs to a retired probe and cannot be reused")
    rows = archive(conn, check["span"], probe["probe_version"])
    return {"check": code, "sample": sample_id, **fit(rows, sample)}


def sign(conn, code, proof, actor):
    window = editable(conn, code)
    wipe = cleared(conn, code)
    heads = passable(conn, wipe)
    if wipe["wiped_by"] == actor:
        raise DomainError(409, "Opening requires a supervisor distinct from the wiping operator")
    sample = latest_window(conn, code)
    if not sample or sample["observed_at"] < wipe["checked_at"]:
        raise DomainError(409, "Take a fresh environmental reading after the physical dry recheck")
    probe = require_active(conn, window["span"])
    _require_current_probe(sample, probe)
    task = conn.execute(
        "SELECT kind,status,result,invalidated_at FROM jobs WHERE id=%s", (proof.job_id,),
    ).fetchone()
    if not task or task["kind"] != "evaluate_panel_dew" or task["status"] != "succeeded":
        raise DomainError(409, "A completed transition risk report is needed")
    if task["invalidated_at"] is not None:
        raise DomainError(409, "That risk report was built on a probe version that has since been replaced")
    result = task["result"]
    if (result["check"], result["sample"], result["finding"]) != (code, sample["id"], "monitor"):
        raise DomainError(409, "Current field data failed the condensation risk requirement")
    if result.get("probe_version") != probe["probe_version"]:
        raise DomainError(409, "The risk report was fitted on a different probe version than the current reading")
    if result["archive_sha256"] != digest(archive(conn, window["span"], probe["probe_version"])):
        raise DomainError(409, "Span transition archive changed after prediction")
    return conn.execute(
        """
        INSERT INTO span_openings(check_code,model_job,wipe,east_check,west_check,handoff_ref,signed_by,
                                  wet_probability,probe_version,archive_sha256,model_result)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """, (code, proof.job_id, wipe["id"], heads["east"]["id"], heads["west"]["id"], proof.handoff_ref,
              actor, result["wet_probability"], probe["probe_version"], result["archive_sha256"],
              Jsonb(result)),
    ).fetchone()


def report(conn, code):
    return conn.execute(
        "SELECT * FROM span_openings WHERE check_code=%s", (code,),
    ).fetchone()


def risk(conn, code):
    """Latest risk evaluation for this check as one clear signable/stop verdict.

    A signed opening is immutable: it keeps the probability and probe version
    that were true when it was signed, so a later probe switch never rewrites
    the record for that already-open span check.
    """
    signed = report(conn, code)
    if signed is not None:
        return {
            "job_id": signed["model_job"], "verdict": "signed",
            "reason": "This span check was already signed open",
            "wet_probability": signed["wet_probability"],
            "probe_version": signed["probe_version"],
        }
    sample = latest_window(conn, code)
    probe = require_active(conn, _span_of(conn, code))
    row = conn.execute(
        "SELECT id, status, result, error, invalidated_at, invalid_reason "
        "FROM jobs WHERE kind='evaluate_panel_dew' AND payload->>'check'=%s "
        "ORDER BY id DESC LIMIT 1", (code,),
    ).fetchone()
    if row is None:
        return {"job_id": None, "verdict": "pending", "reason": "No transition report has been requested",
                "probe_version": probe["probe_version"]}
    base = {"job_id": row["id"], "probe_version": probe["probe_version"]}
    if row["invalidated_at"] is not None:
        return {**base, "verdict": "stop", "reason": row["invalid_reason"], "superseded": True}
    if row["status"] == "queued":
        return {**base, "verdict": "pending", "reason": "Transition report is still queued"}
    if row["status"] != "succeeded" or row["result"] is None:
        return {**base, "verdict": "stop", "reason": row["error"] or "Transition report did not complete"}
    result = row["result"]
    if not sample or result["sample"] != sample["id"]:
        return {**base, "verdict": "pending",
                "reason": "The latest field reading is newer than this report; request a new transition report"}
    if result.get("probe_version") != probe["probe_version"]:
        return {**base, "verdict": "stop", "reason": "Report was fitted on a probe version that is no longer current"}
    verdict = "signable" if result["finding"] == "monitor" else "stop"
    return {
        **base, "verdict": verdict, "reason": result["finding"],
        "wet_probability": result["wet_probability"],
        "sample": result["sample"], "sample_count": result.get("sample_count"),
    }
