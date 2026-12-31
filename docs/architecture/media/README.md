# Architecture media

> Media plan for the root [README.md](../../README.md). The README links committed files only; pending rows stay commented or annotated there until recorded.
>
> **2026-12-31 (walkthrough MP4)**: The walkthrough slot is revived as a committed MP4 — `docuvision-walkthrough.mp4` (54.5s, 1080p30, H.264, silent, 3.4 MB) replaces G1–G3 GIFs in the root README. Inline playback uses a `user-attachments` attachment URL (GitHub does not render committed-file MP4s as players); the committed file stays as the downloadable source of truth. GIF plan (M1–M5) remains retired.
>
> **2026-12-27 (README refresh v1.15)**: GIF recording plan for M1–M5 is **retired** — the README moves to high-resolution stills (gallery strategy: one shooting session feeds both the Upwork Catalog and the README). The recording guide below is kept for reference; slots can be revived by flipping status back.
>
> **Lite retired in v1.8**: G4 (`DocVision_Lite.gif`) removed from plan and repo.

## Status overview

| ID | File | Scenario | Status |
|----|------|----------|--------|
| V1 | `docuvision-walkthrough.mp4` | Invoice + receipt KIE walkthrough (v1.15 UI: fields, validation, tables, Proof Pack, Sheets, Review List) | **In repo** (README) — inline player via `user-attachments/assets/580cf0e4-bbd9-4ff0-a9dd-d371231b7208` (2026-12-31) |
| G1 | `DocVision_table.gif` | Layout → Tables | **Retired** (2026-12-31, superseded by V1 MP4) — file kept in repo, unlinked |
| G2 | `DocVision_receipt.gif` | Receipt KIE → Fields | **Retired** (2026-12-31, superseded by V1 MP4) — file kept in repo, unlinked |
| G3 | `DocVision_Invoice.gif` | Invoice KIE → Fields | **Retired** (2026-12-31, superseded by V1 MP4) — file kept in repo, unlinked |
| G4 | `DocVision_Lite.gif` | Lite walkthrough | Removed (Lite retired v1.8) |
| G5 | `M1_pro_map_bank_statement.gif` | Table mapping — bank statement | **Retired** (2026-12-27, stills strategy) |
| G6 | `M2_pro_map_invoice_line_items.gif` | Table mapping — invoice lines | **Retired** (2026-12-27, stills strategy) |
| G7 | `M3_pro_batch_mapped_excel.gif` | Batch MappedRows XLSX | **Retired** (2026-12-27, stills strategy) |
| G8 | `M4_pro_hitl_review.gif` | HITL Reviews edit → Save → Approve | **Retired** (2026-12-27, stills strategy) |
| G9 | `M5_pro_pdf_tools_merge.gif` | PDF Tools merge | **Retired** (optional, never recorded) |
| — | `PDF Parsing Document AI.gif` | unreferenced legacy asset | In repo, not linked (reference candidate; do not link without a quality pass) |
| — | `docuvision-ui.png` | former hero screenshot | **In repo**, no longer linked (replaced by S1) |
| — | `docuvision-ui-annotated.png` | Annotated UI overview (6 numbered regions) | **In repo** — replaces root README UI bullet list (2026-12-29) |

### Stills plan (active — replaces GIF plan)

| ID | Target slot in README | Source | Status |
|----|------------------------|--------|--------|
| S1 | Hero (cover: original vs extracted, A/B) | gallery fig. 1 (`gallery_ready/`) | **In repo** — `docuvision-cover-ab.png` (2026-12-27) |
| S2 | Proof & verification — VALIDATION all-green | gallery fig. 2 | **In repo** — `docuvision-validation-green.png` (2026-12-27) |
| S3 | Proof & verification — Review List modal | gallery fig. 9 | **In repo** — `docuvision-review-list.png` (2026-12-27) |
| S4 | Proof & verification — Proof Pack download | gallery fig. 10 | **In repo** — `docuvision-proof-pack.png` (2026-12-27) |
| S5 | Proof & verification — Sheets landing | gallery fig. 11 | **In repo** — `docuvision-sheets-landing.png` (2026-12-28; unblocked by P-061 fix merge `2357141`) |

Still spec: source export 2000×1500 (4:3), ≤4000px, <10 MB; README references committed files only.

Also in repo: `docuvision-ui.png` — former hero screenshot for the root README (unlinked since S1 landed; kept as a fallback).

Do **not** record: Settings (disabled), searchable PDF API (`501`).

---

## Pro — retired (G1–G3, superseded by V1 MP4 2026-12-31)

| File | Scenario | Notes |
|------|----------|-------|
| `DocVision_table.gif` | Layout analysis + tables | Pre-v1.15 recording (2026-05-18); unlinked |
| `DocVision_receipt.gif` | Receipt KIE | Pre-v1.15 recording (2026-05-18); unlinked |
| `DocVision_Invoice.gif` | Invoice KIE | Pre-v1.15 recording (2026-05-18); unlinked |

---

## Pro — GIF recording guide (RETIRED 2026-12-27 — reference only)

> Kept for reference in case GIF slots are revived. The root README no longer carries these pending slots.

| File | Scenario | Duration | Key frames |
|------|----------|----------|------------|
| `M1_pro_map_bank_statement.gif` | Table mapping — bank statement | 25–35s | Upload → eligibility *Ready for table mapping* → Options **Table mapping** → Template **Bank statement** → Run → **Mapped rows** → Result JSON |
| `M2_pro_map_invoice_line_items.gif` | Table mapping — invoice lines | 20–30s | Same with `invoice_line_items_sample.pdf` / Template **Invoice line items** |
| `M3_pro_batch_mapped_excel.gif` | Batch MappedRows XLSX | 30–40s | Batch tab → 3 PDFs (`mapped_bank_statement_3`) → Start → **Download Excel** → **MappedRows** sheet |
| `M4_pro_hitl_review.gif` | HITL Reviews | 25–35s | Reviews tab → edit field → **Save fields** → **Approve** → confirm updated fields (optional subtitle: queue survives restart, v1.5 SQLite) |
| `M5_pro_pdf_tools_merge.gif` | PDF Tools merge | 15–25s | PDF Tools → select ≥2 PDFs → **Merge & Download** → open merged file |

### Recording checklist (Pro)

- Resolution 1280×720; browser zoom 100%; hide bookmarks bar.
- `DEBUG=false python run.py` from `backend/`; for KIE/HITL set `DOCUVISION_KIE_WARMUP=1` and wait until `/health` reports KIE ready.
- Samples: `test_data/testfiles/GeneralFiles/bank_statement_sample.pdf`; `test_data/testfiles/invoices/invoice_line_items_sample.pdf`.
- ffmpeg target **under 5 MB** (10–15 fps, width 960 if needed).
- Do **not** imply HITL reviews table-mapping rows (table mapping path does not enqueue HITL).

### API preflight (before G5–G7)

```bash
cd ~/DocuVision && bash test_data/scripts/run_m1_table_mapping_acceptance.sh
# Tencent: cd /workspace/DocuVision && bash test_data/scripts/run_m1_table_mapping_acceptance.sh
# Non-standard path: export DOCUVISION_ROOT=/path/to/DocuVision

pwsh -File test_data/scripts/run_batch_mapped_acceptance.ps1
```

Pass = `MAP-TEMPLATE-001 pass` + `M1 acceptance PASSED` + `MAPPED-BATCH-001` (artifacts under `test_data/local/`).

### After recording (applies to stills S1–S5)

1. Export stills to this directory (or a `stills/` subfolder), ≤10 MB each.
2. Replace the matching `<!-- HERO/S<n>_SLOT -->` placeholders in the root [README.md](../../README.md).
3. Flip the Status column in **Stills plan** above from **Pending shoot** → **In repo**.
4. Note the landing in the next release notes.

---

## README hang-link snippet (RETIRED — reference only)

```markdown
**Table mapping — bank statement**

![Table mapping bank statement](docs/architecture/media/M1_pro_map_bank_statement.gif)

**Table mapping — invoice line items**

![Table mapping invoice line items](docs/architecture/media/M2_pro_map_invoice_line_items.gif)

**Batch → Excel MappedRows**

![Batch MappedRows Excel](docs/architecture/media/M3_pro_batch_mapped_excel.gif)

**HITL Reviews**

![HITL review edit and approve](docs/architecture/media/M4_pro_hitl_review.gif)

**PDF Tools — merge** (optional)

![PDF Tools merge](docs/architecture/media/M5_pro_pdf_tools_merge.gif)
```
