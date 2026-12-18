"""Accounting ingest route: POST /api/v1/accounting/ingest (P-054).

No ``prefix`` on the APIRouter — the path is written in full so the OpenAPI
contract is explicit. Parsing is pure CPU work (pandas/openpyxl); the route is
immediately usable by demo/external callers via multipart upload.
"""
from __future__ import annotations

import os
import tempfile

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.services.accounting_ingest.models import AccountingIngest
from app.services.accounting_ingest.parsers import parse_export

router = APIRouter()


@router.post("/api/v1/accounting/ingest", response_model=AccountingIngest)
async def ingest_accounting(
    file: UploadFile = File(...),
    source: str = Form(...),
    report_type: str = Form(...),
    period: str = Form(...),
    currency: str = Form(...),
) -> AccountingIngest:
    """Parse one accounting export (CSV/XLSX) into the normalized schema."""
    suffix = os.path.splitext(file.filename or "")[1] or ""
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await file.read())
        in_path = tmp.name
    try:
        return parse_export(
            in_path,
            source=source,  # type: ignore[arg-type]
            report_type=report_type,  # type: ignore[arg-type]
            period=period,
            currency=currency,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        if os.path.exists(in_path):
            os.unlink(in_path)
