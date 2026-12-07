"""Expose bridge span check, drying, heads and signed handoff evidence."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import access_heads, opening_jobs, span_registry, transition_model, wipe_windows
from domain.contracts import CheckInput, GateInput, OpeningInput, ReferenceInput, WindowInput, WipeInput

router = APIRouter(tags=["玻璃步桥除露与交班"])


@router.get("/glass-spans")
def inventory(_actor=Depends(allow())):
    with transaction() as conn:
        return {"panels": conn.execute("SELECT * FROM glass_spans ORDER BY code LIMIT 100").fetchall()}


@router.post("/glass-spans/{code}/transition-history", status_code=201)
def reference(code: str, body: ReferenceInput, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        span_registry.span(conn, code)
        return transition_model.add_sample(conn, code, body)


@router.post("/span-checks", status_code=201)
def schedule(body: CheckInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return span_registry.schedule(conn, body, actor["username"])


@router.get("/span-checks/{code}")
def detail(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        wipe = wipe_windows.latest(conn, code)
        return {"check": span_registry.get(conn, code), "latest_window": span_registry.latest_window(conn, code),
                "wipe": wipe, "heads": access_heads.current(conn, wipe), "opening": opening_jobs.report(conn, code)}


@router.post("/span-checks/{code}/window", status_code=201)
def observe(code: str, body: WindowInput, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return span_registry.register_window(conn, code, body)


@router.post("/span-checks/{code}/transition", status_code=202)
def queue(code: str, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return opening_jobs.submit(conn, code)


@router.post("/span-checks/{code}/wipe", status_code=201)
def wipe(code: str, body: WipeInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return wipe_windows.record(conn, code, body, actor["username"])


@router.post("/span-checks/{code}/gate-heads", status_code=201)
def gate(code: str, body: GateInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return access_heads.attest(conn, code, body, actor["username"])


@router.post("/span-checks/{code}/opening", status_code=201)
def sign(code: str, body: OpeningInput, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return opening_jobs.sign(conn, code, body, actor["username"])
