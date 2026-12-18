"""Accounting ingest layer (P-054): accounting exports -> normalized schema.

Modules:
    models      -- AccountingIngest schema (frozen field names), single source of truth
    validators  -- AccountingIngestError family + fail-loudly numeric/balance checks
    parsers     -- four report specs (trial_balance/ar_ap_aging/budget/gl_detail)

Independence discipline: this package uses only stdlib / pandas / openpyxl /
pydantic and shared core imports. It must never import other service domains
(service_dependency_allowlist.json has an empty frozen edge set).
"""
