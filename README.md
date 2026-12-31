# DocuVision

**Open-source & self-hostable · Conservation-validated extraction · Field fill rate + presence states**

DocuVision is an intelligent document processing stack built on [PaddleX](https://github.com/PaddlePaddle/PaddleX) and Qwen2.5-VL. It targets a **self-hosted**, **Azure Document Intelligence–style** workflow: layout and OCR, tables and figures, optional formulas and seals, and document-level **KIE** (key information extraction) — **no third-party API; your documents stay with you**.

*Bring your sample set — we extract, you verify.*

---

## UI overview

![DocuVision — original invoice (left) next to the extracted and validated result (right)](docs/architecture/media/docuvision-cover-ab.png)

The web UI is a static single-page app under `frontend/` (no Node build). Layout matches `frontend/index.html` and `frontend/README_FRONTEND.md`.

![DocuVision annotated UI overview — 1 top navigation, 2 upload + processing queue, 3 run analysis / options, 4 document preview + pagination, 5 results: fields, items, validation, 6 status bar](docs/architecture/media/docuvision-ui-annotated.png)

### Example (recorded walkthrough)

https://github.com/user-attachments/assets/580cf0e4-bbd9-4ff0-a9dd-d371231b7208

54.5s · 1080p · silent (burned-in English captions) · 3.4 MB. One continuous session: upload an invoice, choose the Invoice schema, and inspect field-to-source traceability, deterministic conservation validation, detected tables, an audit-ready Proof Pack download, and a one-click push to Google Sheets. A second receipt run shows a failing check flagged in the Review List and routed straight to the failing rule — never silently corrected.

| Time | Scenario |
|---|---|
| 0:00–0:30 | Invoice KIE — upload, schema, Result JSON, field trace, validation, tables, Proof Pack, Sheets |
| 0:30–0:48 | Receipt exception — VALIDATION fail, Review List modal, jump to failing rule |
| 0:48–0:54 | Summary card |

The source MP4 is committed to the repo: [docuvision-walkthrough.mp4](docs/architecture/media/docuvision-walkthrough.mp4) (plays inline via the attachment above; download link works everywhere). High-resolution stills of validation, Review List, Proof Pack and Sheets are under [Proof & verification](#proof--verification) below. Recording specs: [media plan](docs/architecture/media/README.md). Legacy walkthrough GIFs and GIF slots (table mapping / batch / HITL) are retired — see the media plan for history.

---

## What's new in v1.15.0 (2026-12-26)

| Capability | What it does | Source |
|---|---|---|
| **KIE enhanced right panel** | Five-section direct render for invoice/receipt results (pills → fields cards → line items → validation → delivery actions) | PR #136–#139 · [CHANGELOG [1.15.0]](CHANGELOG.md) |
| **Conservation-validated extraction** | Deterministic validation panel (e.g. `subtotal == Σ items`, `total == subtotal + tax`) plus per-field presence states and line-item integrity fixes | PR #140/#141 |
| **Delivery actions** | **Review List** (exception-first review modal), **Export Proof Pack** (auditable evidence zip), **Push to Google Sheets** (idempotent single-task push, credentials never persisted) | PR #142 |
| **Accounting export ingest** | Four report types × two platforms (CSV/XLSX) → normalized schema via `POST /api/v1/accounting/ingest`, fail-loudly contract | P-054 |

Full history: [CHANGELOG.md](CHANGELOG.md) (25 releases; latest tag `v1.15.0`).

---

## Proof & verification

Built for teams who must **show their work** — not just trust a black box:

- **VALIDATION panel** — every extraction runs deterministic conservation checks (sums, tax, item counts) and reports pass/fail per rule inline. Field-level **presence states** (`present` / `not present`) are explicit — no silent guessing.
- **Review List** — flagged checks surface in one click: an exception-first modal routes you straight to the failing rule.
  ![Review List modal with one failing check](docs/architecture/media/docuvision-review-list.png)
- **Export Proof Pack** — one click downloads an auditable evidence zip: annotated PDF, original image, HTML report, JSON report, manifest.
  ![Proof Pack download confirmation](docs/architecture/media/docuvision-proof-pack.png)
- **Push to Google Sheets** — idempotent write to a sheet you own (one grant, revocable anytime); credentials never touch the repo, logs, or API responses.
  ![Sheets landing — one click writes the validated result to your own Google Sheet](docs/architecture/media/docuvision-sheets-landing.png)

![VALIDATION panel with all conservation checks passing](docs/architecture/media/docuvision-validation-green.png)

> Stills S1–S5 landed from the 2026-12-27/28 gallery shoots (2000×1500 PNG). Recording specs: [media plan](docs/architecture/media/README.md).

---

## Repository layout

```
DocuVision/
├── backend/           # FastAPI Pro app (:8000), orchestrator, PaddleX, Qwen KIE
├── frontend/          # Pro static SPA
├── packages/docuvision-core/  # Shared utils + table column mapping
├── scripts/           # Audit gates (docs-refs, frontend baseline) + cloud evidence scripts
├── docs/
│   ├── architecture/  # Design specs, media, cloud validation
│   ├── integrations/  # n8n templates, webhook events, REST API reference
│   ├── demo/          # Trial packs and case studies
│   └── release/       # Release archive
└── test_data/         # acceptance, testfiles, Azure refs; local excluded
```

---

## DocuVision Pro

> **Single track**: DocuVision Lite (CPU tier, `:8001`) was **retired in v1.8**; `apps/lite/**` removed (see [CHANGELOG.md](CHANGELOG.md) §1.8).

| | **Pro** |
|---|---------|
| Port | `:8000` |
| Stack | PP-StructureV3 + Qwen2.5-VL KIE (+ runtime query fields) |
| Best for | Layout, 5-type KIE + optional custom field names, conservation-validated invoice/receipt results, proof pack + Sheets delivery, GPU throughput |
| Run | `cd backend && python run.py` |
| UI | `frontend/index.html` |

Limitations: [Known limitations](docs/release/KNOWN_LIMITATIONS.md).

---

## Getting started (outline)

### Pro (GPU recommended)

1. **Environment**: GPU recommended for production-like latency.
2. **Python dependencies**: `cd backend && pip install -r requirements.txt` (CPU-safe base subset; GPU stack via the Self-hosted Deployment add-on).
3. **Configuration**: create `backend/.env` from the minimal defaults template (`backend/.env.cloud`). Do not commit secrets.
4. **Run the API** (from `backend/`):

   ```bash
   python run.py
   ```

   The frontend defaults to `http://localhost:8000/api/v1`; adjust `frontend/app.js` if needed.
5. **Open the UI**: open or serve `frontend/index.html`.
6. **Optional — Google Sheets push (trial)**: share your sheet with the operator's service account; see [sheets-credentials-setup.md](docs/sheets-credentials-setup.md).
7. **Optional — trial / integrations**: [n8n templates](docs/integrations/n8n/README.md) · [webhook events](docs/integrations/webhook-events.md).
8. **Cloud / KIE regression** (optional): see [docs/architecture/CLOUD_VALIDATION.md](docs/architecture/CLOUD_VALIDATION.md) and [docs/architecture/kie.md](docs/architecture/kie.md).
9. **Release notes**: [CHANGELOG.md](CHANGELOG.md) (latest: v1.15.0) · [Known limitations](docs/release/KNOWN_LIMITATIONS.md) · KIE regression: [CLOUD_VALIDATION.md](docs/architecture/CLOUD_VALIDATION.md)

---

## Documentation

- **Index**: [docs/README.md](docs/README.md)
- **System design**: [docuvision-system-design.md](docs/architecture/docuvision-system-design.md)
- **Cloud validation**: [CLOUD_VALIDATION.md](docs/architecture/CLOUD_VALIDATION.md)
- **REST API & integrations**: [rest-api.md](docs/integrations/rest-api.md) · [n8n](docs/integrations/n8n/README.md) · [webhook events](docs/integrations/webhook-events.md)
- **Acceptance**: [test_data/acceptance/README.md](test_data/acceptance/README.md)
- **Release archive**: [docs/release/README.md](docs/release/README.md)

---

## License

DocuVision is **dual-licensed**:

- **Open source — [GNU AGPL-3.0](LICENSE)**: free for open-source use, modification and self-hosting. If you run a modified version as a network service, AGPL-3.0 requires you to offer that version's source to its users.
- **Commercial**: for closed-source distribution or internal business deployments without AGPL obligations, a commercial license is available — contact **livezingy@163.com**.
