# Google Sheets Push — Credentials Setup Guide

> 适用版本：DocuVision ≥ v1.14.1（P-KIE-P4 合入后）。功能：在结果页点击 **Push to Google Sheets**，将当前任务的 KIE 字段行写入你的 Google Sheet（按 task_id 幂等 upsert，重复推送不会产生重复行）。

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
- Restart the service. In the UI, open a completed invoice/receipt task → **Push to Google Sheets** → on success the button shows a confirmation with the spreadsheet link.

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
| Push succeeds but **no rows appear** | Wrong tab / filters — rows upsert by `task_id` on the first worksheet | Check the worksheet named in the response link |
| Error text looks generic | By design — credential values and upstream error details are sanitized and never logged or returned | Re-check Steps 1-3; see your own `.env` and sheet share |

## FAQ

**Q: Do I need my own Google Cloud project?**
A: Path A (self-hosted) — yes. Path B (trial) — no, only a share action.

**Q: Can multiple tasks push to the same sheet?**
A: Yes — rows are keyed by `task_id` and upserted in place, so re-pushing a task replaces its rows instead of duplicating them.

**Q: Does DocuVision store my Google credentials?**
A: No. Self-hosted keeps the key file on your own machine, referenced by path only; the value never enters the repo, logs, or API responses. Trial mode uses the operator's service account with an explicit per-sheet share you control.

**Q: Is OAuth ("Connect with Google" button) available?**
A: Not in the current release. Self-hosted deployments that prefer OAuth can run a Google OAuth client themselves — this is on the roadmap, but service-account setup is the supported path today.
