"""Dispatch deck condensation transition jobs."""
from core.errors import DomainError
from domain.opening_jobs import evaluate


def run(conn, kind, payload):
    if kind != "evaluate_panel_dew":
        raise DomainError(422, "Unknown pane fog transition task")
    return evaluate(conn, payload["check"], payload["sample"], payload.get("probe_version"))
