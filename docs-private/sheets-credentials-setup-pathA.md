# Private deployment setup — Google Sheets Credentials (Path A)

> Moved out of public HEAD under Catalog tier B (Ying 2026-12-29 ruling): self-hosted credential setup is add-on knowledge.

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
