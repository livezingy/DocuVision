# Google Sheets Push — Credentials Setup Guide

> 适用版本：DocuVision ≥ v1.14.1（P-KIE-P4 合入后）；P-061（v1.15.x）起 KIE 行真正落表。功能：在结果页点击 **Push to Google Sheets**，将当前任务的 KIE 字段行写入你的 Google Sheet（按 task_id 幂等 upsert，重复推送不会产生重复行）。
>
> **写入哪些工作表**（首次推送时自动创建；`<DocType>` 取任务识别类型，如 `Invoice` / `Receipt`）：
>
> | 工作表 | 一行代表 | 列 |
> |---|---|---|
> | `KIE_<DocType>`（如 `KIE_Invoice` / `KIE_Receipt`） | 一个任务的识别字段 | `task_id` · `file_name` · 该模板的全部标量字段（Invoice 23 列 / Receipt 14 列，列顺序 = 模板 schema 顺序） |
> | `LineItems` | 一条明细行（仅有明细的模板） | `task_id` · `file_name` · `doc_type` · `line_no` · 明细列并集 9 列（description / quantity / unit / unit_price / tax / amount / total_price / product_code / item_date） |
> | `MappedRows`（或请求体指定的工作表） | 一行表格映射结果（仅带表格模板 / 自定义列映射的任务） | 既有映射行面，P-061 零改动 |
>
> 识别字段行与映射行**不会共表**：若目标工作表已存在且表头不同，推送会失败（fail-closed，不会覆盖你的表）。`document_type = auto` 或识别未产出的任务没有可写行，页面会给出琥珀色提示 **No rows pushed: …**（见 Troubleshooting）。

---

## Path A · Self-hosted deployment（客户自托管）

Four steps, ~10 minutes, one-time.

### Step 1 — Enable the Google Sheets API

1. Go to [Google Cloud Console](https://console.cloud.google.com) → create (or select) a project.
2. **APIs & Services → Library** → search **Google Sheets API** → **Enable**.
3. Also enable **Google Drive API** (used by the client library for spreadsheet access).

### Step 2 — Create a Service Account and download the JSON key

1. **APIs & Services → Credentials → Create Credentials → Service account**.
2. Name it (e.g. `docuvision-sheets`), no project roles needed.
3. Open the service account → **Keys → Add key → Create new key → JSON** → download.
4. Store it locally, e.g. `/etc/docuvision/service-account.json`. **Do not commit it to git or share it in chat.**

### Step 3 — Share your Google Sheet with the service account

1. Open the Google Sheet you want rows written to.
2. **Share** → paste the service account's email (shown in the JSON as `client_email`, e.g. `docuvision-sheets@your-project.iam.gserviceaccount.com`) → role **Editor** → send.

> Without this share, writes fail with a permission error — this is the most common miss.

### Step 4 — Configure and restart

Add to the deployment `.env` (next to your other DocuVision settings):

```bash
GOOGLE_SERVICE_ACCOUNT_FILE=/etc/docuvision/service-account.json
GOOGLE_SHEETS_SPREADSHEET_ID=<your sheet ID>
```

- The sheet ID is the long string in the sheet URL: `https://docs.google.com/spreadsheets/d/`**`<your sheet ID>`**`/edit`
- `GOOGLE_APPLICATION_CREDENTIALS` is accepted as an alias for the file path variable.
- Restart the service. In the UI, open a completed invoice/receipt task → **Push to Google Sheets** → on success a green confirmation shows the spreadsheet link and the tabs `KIE_<DocType>` (+ `LineItems` when the document has line items) appear in the sheet; when nothing is writable an amber **No rows pushed: …** notice names the reason instead.

---

## Path B · Trial / managed instance（试用单 · Ying 托管实例）

No GCP setup needed — one share action.

1. Create (or open) the Google Sheet where you want the extracted rows.
2. **Share → Editor** with the service-account email provided in your trial message (it looks like `...@....iam.gserviceaccount.com`).
3. Send the sheet URL back to us. We push the processed rows directly — you watch them land in your own sheet.

**Security note**: the service account can only see sheets explicitly shared with it (one sheet, one grant). It cannot browse your Drive, and you can revoke the share at any time to cut off access.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Button click → **"Sheets not configured" (HTTP 409)** | `GOOGLE_SERVICE_ACCOUNT_FILE` or `GOOGLE_SHEETS_SPREADSHEET_ID` missing | Set both vars in `.env`, restart |
| Push fails with **permission error** | Sheet not shared with the service-account email, or shared read-only | Re-share as **Editor** (Step 3) |
| Push fails mentioning **API not enabled** | Sheets API / Drive API disabled in the project | Step 1, enable both |
| Amber notice **"No rows pushed: no mapping rows, no kie rows"** | The task has nothing writable — KIE did not produce fields (e.g. `document_type = auto`, KIE skipped/failed) and there are no mapping rows | Pick an explicit Invoice / Receipt mode and re-run the analysis, then push again |
| Amber notice **"No rows pushed: no mapping rows"** | The task is not a KIE task and carries no table-mapping rows either | Nothing to push for this task type |
| Green success but **rows are not where you look** | KIE fields land in the `KIE_<DocType>` tab (line items in `LineItems`), not in the first tab; mapping rows still go to `MappedRows` / the worksheet you passed | Open the tab named in the confirmation — the response `worksheets` list names every tab written |
| Push fails with **"worksheet header mismatch"** | A tab with the same name already exists with a different header (fail-closed: never clobbers your sheet) | Rename or remove that tab, or push to a fresh spreadsheet |
| Error text looks generic | By design — credential values and upstream error details are sanitized and never logged or returned | Re-check Steps 1-3; see your own `.env` and sheet share |

## FAQ

**Q: Do I need my own Google Cloud project?**
A: Path A (self-hosted) — yes. Path B (trial) — no, only a share action.

**Q: Can multiple tasks push to the same sheet?**
A: Yes — rows are keyed by `task_id` and upserted in place, so re-pushing a task replaces its rows instead of duplicating them (the same holds per tab: `KIE_<DocType>` and `LineItems` are both task-scoped).

**Q: Which tab receives my invoice fields?**
A: `KIE_Invoice` (one row per task, 23 schema columns); receipts go to `KIE_Receipt` (14 columns) and line items to the shared `LineItems` tab. Tabs are created on first push; an existing tab with a different header makes the push fail instead of overwriting it.

**Q: Does DocuVision store my Google credentials?**
A: No. Self-hosted keeps the key file on your own machine, referenced by path only; the value never enters the repo, logs, or API responses. Trial mode uses the operator's service account with an explicit per-sheet share you control.

**Q: Is OAuth ("Connect with Google" button) available?**
A: Not in the current release. Self-hosted deployments that prefer OAuth can run a Google OAuth client themselves — this is on the roadmap, but service-account setup is the supported path today.
