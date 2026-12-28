/**
 * P-KIE-P4 W2/W3 - enhanced footer export actions (Proof Pack + Push to Sheets).
 *
 * Wires the two footer buttons inside the enhanced result footer:
 *   btnExportProofPack -> GET /tasks/{id}/proofpack -> zip download
 *   btnPushSheets      -> POST /tasks/{id}/sheets-push -> success / warning / error notify
 * Both stay enabled only while a completed task is loaded; failures surface via
 * showNotification (never silent) and there is no automatic retry.
 * P-061: a `skipped` response (nothing writable) is rendered as an amber warning
 * that names the reason — never as the green zero-row success toast it used to be.
 */
import { currentTaskId } from '../preview-state.js';
import { API_BASE_URL } from '../api-config.js';
import { showNotification } from '../notifications.js';

const PROOF_BTN_ID = 'btnExportProofPack';
const SHEETS_BTN_ID = 'btnPushSheets';
const PROOF_LABEL = 'Export Proof Pack';
const PROOF_BUSY_LABEL = 'Exporting…';
const SHEETS_LABEL = 'Push to Google Sheets';
const SHEETS_BUSY_LABEL = 'Pushing…';
const SANITIZE_FILENAME_RE = /[^A-Za-z0-9._-]+/g;

let proofBusy = false;
let sheetsBusy = false;

function buttonById(id) {
    return document.getElementById(id);
}

function syncExportActionButtons() {
    const hasTask = Boolean(currentTaskId);
    const proofBtn = buttonById(PROOF_BTN_ID);
    const sheetsBtn = buttonById(SHEETS_BTN_ID);
    if (proofBtn && !proofBusy) proofBtn.disabled = !hasTask;
    if (sheetsBtn && !sheetsBusy) sheetsBtn.disabled = !hasTask;
}

function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    URL.revokeObjectURL(url);
}

async function readErrorDetail(response) {
    try {
        const body = await response.json();
        const detail = body && (body.detail || (body.error && body.error.message));
        if (detail) return String(detail);
    } catch {
        try {
            const text = await response.text();
            if (text) return text;
        } catch {
            /* ignore */
        }
    }
    return '';
}

function filenameFromDisposition(disposition, fallback) {
    const match = String(disposition || '').match(/filename="?([^";\n]+)"?/i);
    const name = match ? match[1].trim() : '';
    return name ? name.replace(SANITIZE_FILENAME_RE, '_') : fallback;
}

export function initResultPanelsExportActions() {
    bindExportActionButtons();
    syncExportActionButtons();
}

/** Called by app.js on every rendered result; enables buttons when a task is loaded. */
export function updateResultExportActions() {
    syncExportActionButtons();
}

/** GET /tasks/{id}/proofpack -> download zip + notify success / failure. */
export async function exportProofPack() {
    const taskId = currentTaskId;
    const proofBtn = buttonById(PROOF_BTN_ID);
    if (!taskId) {
        showNotification('No completed task to export. Run analysis first.', 'error');
        return;
    }
    if (proofBusy) return;
    proofBusy = true;
    if (proofBtn) {
        proofBtn.disabled = true;
        proofBtn.textContent = PROOF_BUSY_LABEL;
    }
    try {
        const response = await fetch(`${API_BASE_URL}/tasks/${taskId}/proofpack`);
        if (!response.ok) {
            const detail = await readErrorDetail(response);
            throw new Error(detail || `HTTP ${response.status}`);
        }
        const blob = await response.blob();
        const filename = filenameFromDisposition(
            response.headers.get('content-disposition'),
            `${taskId}_proofpack.zip`,
        );
        downloadBlob(blob, filename);
        showNotification('Proof Pack downloaded', 'success');
    } catch (error) {
        showNotification(`Proof Pack failed: ${error.message}`, 'error');
    } finally {
        proofBusy = false;
        if (proofBtn) {
            proofBtn.textContent = PROOF_LABEL;
            syncExportActionButtons();
        }
    }
}

/** POST /tasks/{id}/sheets-push -> loading label, success / skipped-warning / error notify (no auto retry). */
export async function pushToSheets() {
    const taskId = currentTaskId;
    const sheetsBtn = buttonById(SHEETS_BTN_ID);
    if (!taskId) {
        showNotification('No completed task to push. Run analysis first.', 'error');
        return;
    }
    if (sheetsBusy) return;
    sheetsBusy = true;
    if (sheetsBtn) {
        sheetsBtn.disabled = true;
        sheetsBtn.textContent = SHEETS_BUSY_LABEL;
    }
    try {
        const response = await fetch(`${API_BASE_URL}/tasks/${taskId}/sheets-push`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({}),
        });
        if (!response.ok) {
            const detail = await readErrorDetail(response);
            throw new Error(detail || `HTTP ${response.status}`);
        }
        const data = await response.json().catch(() => ({}));
        // P-061: nothing writable -> the backend answers 200 with `skipped`; that is a
        // warning naming the reason, not a green zero-row success toast.
        if (data && data.skipped) {
            const reason = String(data.skipped).trim() || 'no writable rows';
            showNotification(`No rows pushed: ${reason}`, 'warning');
            return;
        }
        const appended = data && data.appended !== undefined && data.appended !== null
            ? Number(data.appended)
            : null;
        let message = 'Pushed to Google Sheets';
        if (appended !== null && Number.isFinite(appended)) {
            message = `Pushed ${appended} row${appended === 1 ? '' : 's'} to Google Sheets`;
        }
        if (data && typeof data.spreadsheet_url === 'string' && data.spreadsheet_url) {
            message += ` (${data.spreadsheet_url})`;
        }
        showNotification(message, 'success');
    } catch (error) {
        showNotification(`Push to Google Sheets failed: ${error.message}`, 'error');
    } finally {
        sheetsBusy = false;
        if (sheetsBtn) {
            sheetsBtn.textContent = SHEETS_LABEL;
            syncExportActionButtons();
        }
    }
}

function bindExportActionButtons() {
    const proofBtn = buttonById(PROOF_BTN_ID);
    if (proofBtn && proofBtn.dataset.bound !== '1') {
        proofBtn.dataset.bound = '1';
        proofBtn.addEventListener('click', () => { exportProofPack(); });
    }
    const sheetsBtn = buttonById(SHEETS_BTN_ID);
    if (sheetsBtn && sheetsBtn.dataset.bound !== '1') {
        sheetsBtn.dataset.bound = '1';
        sheetsBtn.addEventListener('click', () => { pushToSheets(); });
    }
}
