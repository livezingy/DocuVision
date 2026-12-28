/**
 * P-KIE-P4 W2/W3 unit tests: footer export actions
 * (Export Proof Pack download + Push to Google Sheets).
 * Covers: button enable/disable by task state, loading/success/skipped-warning/error
 * states, filename sanitization, error detail passthrough and "no auto retry".
 * P-061: the Sheets `skipped` response is asserted as an amber warning (AC5).
 */
import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest';
import { API_BASE_URL } from '../../modules/api-config.js';
import { resetPreviewState, setTaskId } from '../../modules/preview-state.js';
import {
    initResultPanelsExportActions,
    updateResultExportActions,
    exportProofPack,
    pushToSheets,
} from '../../modules/result-panels/export-actions.js';

function setupDom() {
    document.body.innerHTML = `
      <button id="btnExportProofPack" type="button">Export Proof Pack</button>
      <button id="btnPushSheets" type="button">Push to Google Sheets</button>`;
}

function mockResponse({
    ok = true,
    status = 200,
    jsonBody = {},
    headerValue = null,
} = {}) {
    return {
        ok,
        status,
        headers: {
            get: (name) => (String(name).toLowerCase() === 'content-disposition' ? headerValue : null),
        },
        blob: vi.fn(async () => new Blob(['zip-bytes'])),
        json: vi.fn(async () => jsonBody),
        text: vi.fn(async () => ''),
    };
}

function deferred() {
    let resolve;
    const promise = new Promise((res) => { resolve = res; });
    return { promise, resolve };
}

function lastNotification() {
    const notes = document.querySelectorAll('.notification');
    const node = notes[notes.length - 1];
    if (!node) return null;
    return {
        className: node.className,
        message: node.querySelector('.notification-message')?.textContent || '',
    };
}

describe('export actions (W2/W3)', () => {
    let createObjectURL;
    let revokeObjectURL;
    let clickedAnchors;

    beforeEach(() => {
        setupDom();
        setTaskId(null);
        clickedAnchors = [];
        vi.stubGlobal('fetch', vi.fn());
        createObjectURL = URL.createObjectURL;
        revokeObjectURL = URL.revokeObjectURL;
        URL.createObjectURL = vi.fn(() => 'blob:mock-url');
        URL.revokeObjectURL = vi.fn();
        vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function capture() {
            clickedAnchors.push(this);
        });
    });

    afterEach(() => {
        vi.restoreAllMocks();
        vi.unstubAllGlobals();
        URL.createObjectURL = createObjectURL;
        URL.revokeObjectURL = revokeObjectURL;
        resetPreviewState();
        document.body.innerHTML = '';
    });

    it('initResultPanelsExportActions binds both buttons and tracks task state', () => {
        initResultPanelsExportActions();
        expect(document.getElementById('btnExportProofPack').disabled).toBe(true);
        expect(document.getElementById('btnPushSheets').disabled).toBe(true);

        setTaskId('task-9');
        updateResultExportActions();
        expect(document.getElementById('btnExportProofPack').disabled).toBe(false);
        expect(document.getElementById('btnPushSheets').disabled).toBe(false);

        resetPreviewState();
        updateResultExportActions();
        expect(document.getElementById('btnExportProofPack').disabled).toBe(true);
        expect(document.getElementById('btnPushSheets').disabled).toBe(true);
    });

    it('init wires button clicks to the requests', async () => {
        initResultPanelsExportActions();
        setTaskId('task-3');
        updateResultExportActions();
        fetch.mockResolvedValueOnce(mockResponse({ headerValue: 'attachment; filename="a.zip"' }));
        document.getElementById('btnExportProofPack').click();
        await vi.waitFor(() => {
            expect(clickedAnchors).toHaveLength(1);
        });
        expect(fetch).toHaveBeenCalledTimes(1);
    });

    it('exportProofPack downloads the zip and notifies success', async () => {
        setTaskId('task-9');
        fetch.mockResolvedValueOnce(mockResponse({
            headerValue: 'attachment; filename="invoice_task-9_proofpack.zip"',
        }));
        await exportProofPack();

        expect(fetch).toHaveBeenCalledWith(`${API_BASE_URL}/tasks/task-9/proofpack`);
        expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
        expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:mock-url');
        expect(clickedAnchors).toHaveLength(1);
        expect(clickedAnchors[0].download).toBe('invoice_task-9_proofpack.zip');
        expect(lastNotification()).toMatchObject({
            className: 'notification notification-success',
            message: 'Proof Pack downloaded',
        });
        const btn = document.getElementById('btnExportProofPack');
        expect(btn.textContent).toBe('Export Proof Pack');
        expect(btn.disabled).toBe(false);
    });

    it('exportProofPack sanitizes the filename and falls back when the header is absent', async () => {
        setTaskId('task-7');
        fetch.mockResolvedValueOnce(mockResponse({
            headerValue: 'attachment; filename="bad name?.zip"',
        }));
        await exportProofPack();
        expect(clickedAnchors[0].download).toBe('bad_name_.zip');

        fetch.mockResolvedValueOnce(mockResponse({ headerValue: null }));
        await exportProofPack();
        expect(clickedAnchors[1].download).toBe('task-7_proofpack.zip');
    });

    it('exportProofPack sets a busy label while in flight', async () => {
        setTaskId('task-9');
        const gate = deferred();
        fetch.mockReturnValueOnce(gate.promise);
        const pending = exportProofPack();
        const btn = document.getElementById('btnExportProofPack');
        expect(btn.textContent).toBe('Exporting…');
        expect(btn.disabled).toBe(true);
        gate.resolve(mockResponse({ headerValue: 'attachment; filename="x.zip"' }));
        await pending;
        expect(btn.textContent).toBe('Export Proof Pack');
        expect(btn.disabled).toBe(false);
    });

    it('exportProofPack surfaces the backend detail on failure and downloads nothing', async () => {
        setTaskId('task-9');
        fetch.mockResolvedValueOnce(mockResponse({
            ok: false,
            status: 422,
            jsonBody: { detail: 'No evidence found for proof pack' },
        }));
        await exportProofPack();
        expect(lastNotification().className).toBe('notification notification-error');
        expect(lastNotification().message).toContain('Proof Pack failed');
        expect(lastNotification().message).toContain('No evidence found for proof pack');
        expect(URL.createObjectURL).not.toHaveBeenCalled();
        expect(clickedAnchors).toHaveLength(0);
        expect(document.getElementById('btnExportProofPack').textContent).toBe('Export Proof Pack');
    });

    it('exportProofPack without a task notifies an error and skips the request', async () => {
        setTaskId(null);
        await exportProofPack();
        expect(fetch).not.toHaveBeenCalled();
        expect(lastNotification().className).toBe('notification notification-error');
        expect(lastNotification().message).toContain('No completed task to export');
    });

    it('pushToSheets shows loading then posts one JSON request and notifies success', async () => {
        setTaskId('task-5');
        const gate = deferred();
        fetch.mockReturnValueOnce(gate.promise);
        const pending = pushToSheets();
        const btn = document.getElementById('btnPushSheets');
        expect(btn.textContent).toBe('Pushing…');
        expect(btn.disabled).toBe(true);
        gate.resolve(mockResponse({
            jsonBody: { task_id: 'task-5', appended: 2, spreadsheet_url: 'https://docs.google.com/spreadsheets/d/abc' },
        }));
        await pending;

        expect(fetch).toHaveBeenCalledTimes(1);
        expect(fetch).toHaveBeenCalledWith(`${API_BASE_URL}/tasks/task-5/sheets-push`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: '{}',
        });
        expect(btn.textContent).toBe('Push to Google Sheets');
        expect(btn.disabled).toBe(false);
        expect(lastNotification()).toMatchObject({
            className: 'notification notification-success',
        });
        expect(lastNotification().message).toContain('Pushed 2 rows to Google Sheets');
        expect(lastNotification().message).toContain('https://docs.google.com/spreadsheets/d/abc');
    });

    it('pushToSheets uses singular wording for a one-row response', async () => {
        setTaskId('task-5');
        fetch.mockResolvedValueOnce(mockResponse({ jsonBody: { task_id: 'task-5', appended: 1 } }));
        await pushToSheets();
        expect(lastNotification().message).toBe('Pushed 1 row to Google Sheets');
    });

    // P-061 flipped assertion: a skipped push used to be pinned here as the green
    // zero-row "Pushed … to Google Sheets" success (the defect's misleading face).
    it('pushToSheets renders a skipped response as a warning, never a green success', async () => {
        setTaskId('task-5');
        fetch.mockResolvedValueOnce(mockResponse({ jsonBody: { task_id: 'task-5', skipped: 'no mapping rows', appended: 0 } }));
        await pushToSheets();
        const note = lastNotification();
        expect(note.className).toBe('notification notification-warning');
        expect(note.message).toBe('No rows pushed: no mapping rows');
        expect(note.message).not.toContain('Pushed 0 rows');
        expect(document.querySelectorAll('.notification-success')).toHaveLength(0);
    });

    it('pushToSheets passes the backend skip reason through and restores the button', async () => {
        setTaskId('task-5');
        fetch.mockResolvedValueOnce(mockResponse({
            jsonBody: { task_id: 'task-5', skipped: 'no mapping rows, no kie rows', appended: 0, replaced_tasks: 0 },
        }));
        await pushToSheets();
        expect(fetch).toHaveBeenCalledTimes(1);
        expect(lastNotification().className).toBe('notification notification-warning');
        expect(lastNotification().message).toBe('No rows pushed: no mapping rows, no kie rows');
        const btn = document.getElementById('btnPushSheets');
        expect(btn.textContent).toBe('Push to Google Sheets');
        expect(btn.disabled).toBe(false);
    });

    it('pushToSheets surfaces the not-configured error and does not retry', async () => {
        setTaskId('task-5');
        fetch.mockResolvedValueOnce(mockResponse({
            ok: false,
            status: 409,
            jsonBody: { detail: 'Sheets export not configured: missing GOOGLE_SERVICE_ACCOUNT_FILE credentials' },
        }));
        await pushToSheets();
        expect(fetch).toHaveBeenCalledTimes(1);
        expect(lastNotification().className).toBe('notification notification-error');
        expect(lastNotification().message).toContain('Push to Google Sheets failed');
        expect(lastNotification().message).toContain('not configured');
        expect(document.getElementById('btnPushSheets').textContent).toBe('Push to Google Sheets');
        expect(document.getElementById('btnPushSheets').disabled).toBe(false);
    });

    it('pushToSheets without a task notifies an error and skips the request', async () => {
        setTaskId(null);
        await pushToSheets();
        expect(fetch).not.toHaveBeenCalled();
        expect(lastNotification().className).toBe('notification notification-error');
        expect(lastNotification().message).toContain('No completed task to push');
    });
});
