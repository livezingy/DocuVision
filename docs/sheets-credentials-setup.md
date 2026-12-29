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
| Amber notice **"No rows pushed: no mapping rows, no kie rows"** | The task has nothing writable — KIE did not produce fields (e.g. `document_type = auto`, KIE skipped/failed) and there are no mapping rows | Pick an explicit Invoice / Receipt mode and re-run the analysis, then push again |
| Amber notice **"No rows pushed: no mapping rows"** | The task is not a KIE task and carries no table-mapping rows either | Nothing to push for this task type |
| Green success but **rows are not where you look** | KIE fields land in the `KIE_<DocType>` tab (line items in `LineItems`), not in the first tab; mapping rows still go to `MappedRows` / the worksheet you passed | Open the tab named in the confirmation — the response `worksheets` list names every tab written |
| Push fails with **"worksheet header mismatch"** | A tab with the same name already exists with a different header (fail-closed: never clobbers your sheet) | Rename or remove that tab, or push to a fresh spreadsheet |
| Error text looks generic | By design — credential values and upstream error details are sanitized and never logged or returned | Check share permission and contact the operator |

## FAQ

**Q: Do I need my own Google Cloud project?**
A: No for trial (Path B) — only a share action. Self-hosted credential setup is available as part of the Self-hosted Deployment add-on.

**Q: Can multiple tasks push to the same sheet?**
A: Yes — rows are keyed by `task_id` and upserted in place, so re-pushing a task replaces its rows instead of duplicating them (the same holds per tab: `KIE_<DocType>` and `LineItems` are both task-scoped).

**Q: Which tab receives my invoice fields?**
A: `KIE_Invoice` (one row per task, 23 schema columns); receipts go to `KIE_Receipt` (14 columns) and line items to the shared `LineItems` tab. Tabs are created on first push; an existing tab with a different header makes the push fail instead of overwriting it.

**Q: Does DocuVision store my Google credentials?**
A: No. Trial mode uses the operator's service account with an explicit per-sheet share you control; credential values never enter the repo, logs, or API responses.

**Q: Is OAuth ("Connect with Google" button) available?**
A: Not in the current release; service-account sharing is the supported path for trial.
