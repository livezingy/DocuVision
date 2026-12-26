/**
 * P-KIE-P2 F2 - conservation validation panel.
 *
 * Data source = three-shape fallback on the task result (P-KIE-P2 P1 fix, mirrors the
 * `_rec_parts` precedent from the trial-revision trace):
 *   result.validation_conservation  (envelope top-level shape)
 *   || result.kie_validation_conservation  (task-result real shape, kie.py:359)
 *   || result.metadata.validation_conservation
 * Old results / backend without the node -> the whole panel is hidden.
 * Failed rows show lhs / rhs actual values (+ note) and feed the Footer
 * `Review List (N flagged)` count (N = passed === false count; hitl reason=conservation).
 */
import { escapeHtml } from '../utils/dom.js';

/** Last rendered result — the Read Review List modal reads the same source. */
let lastValidationResult = null;

/** Module init hook (F6 assembly completeness); binds the footer bridge button. */
export function initResultPanelsValidation(deps = {}) {
    if (deps && typeof deps === 'object') {
        bindReviewListButton();
        bindReviewListModal();
    }
}

/** First non-empty array across the three shapes; missing/empty everywhere -> [] (panel hidden). */
export function validationList(result) {
    const rec = (result && typeof result === 'object') ? result : {};
    const metadata = (rec.metadata && typeof rec.metadata === 'object') ? rec.metadata : {};
    const candidates = [
        rec.validation_conservation,
        rec.kie_validation_conservation,
        metadata.validation_conservation,
    ];
    for (const candidate of candidates) {
        if (Array.isArray(candidate) && candidate.length) return candidate;
    }
    return [];
}

export function countFlaggedValidation(result) {
    return validationList(result).filter((row) => row && row.passed === false).length;
}

function formatValue(val) {
    if (val === null || val === undefined) return '';
    if (typeof val === 'object') {
        try {
            return JSON.stringify(val);
        } catch {
            return String(val);
        }
    }
    return String(val);
}

/** HTML of one validation row; failed rows expand lhs/rhs (+ note). */
export function renderValidationRow(row, index) {
    const item = (row && typeof row === 'object') ? row : {};
    const passed = item.passed === true;
    const markClass = passed ? 'pass' : 'fail';
    const dataAttr = Number.isInteger(index) ? ` data-validation-index="${index}"` : '';
    let html = `<div class="kie-validation-row kie-validation-row--${markClass}"${dataAttr}>`;
    html += `<span class="kie-validation-mark kie-validation-mark--${markClass}">${passed ? '✓' : '✗'}</span>`;
    html += `<span class="kie-validation-equation">${escapeHtml(item.equation == null ? '' : String(item.equation))}</span>`;
    html += '</div>';
    if (!passed) {
        html += '<div class="kie-validation-detail">';
        html += `<span class="kie-validation-detail-lhs">lhs: ${escapeHtml(formatValue(item.lhs))}</span>`;
        html += `<span class="kie-validation-detail-rhs">rhs: ${escapeHtml(formatValue(item.rhs))}</span>`;
        if (item.note != null && String(item.note) !== '') {
            html += `<span class="kie-validation-detail-note">${escapeHtml(String(item.note))}</span>`;
        }
        html += '</div>';
    }
    return html;
}

/** Flagged rows (passed === false) with their index in the full validation list. */
export function reviewListModalItems(result) {
    return validationList(result)
        .map((row, index) => ({ row, index }))
        .filter(({ row }) => row && row.passed === false);
}

function renderReviewListItem({ row, index }) {
    const item = (row && typeof row === 'object') ? row : {};
    const equation = item.equation == null ? '' : String(item.equation);
    let detail = `<span class="review-list-lhs">lhs: ${escapeHtml(formatValue(item.lhs))}</span>`;
    detail += `<span class="review-list-rhs">rhs: ${escapeHtml(formatValue(item.rhs))}</span>`;
    if (item.note != null && String(item.note) !== '') {
        detail += `<span class="review-list-note">${escapeHtml(String(item.note))}</span>`;
    }
    return `<button type="button" class="review-list-item" data-validation-index="${index}">`
        + `<span class="review-list-equation">${escapeHtml(equation)}</span>`
        + `<span class="review-list-detail">${detail}</span>`
        + '</button>';
}

/** Read-only list HTML for the Review List modal (same source as countFlaggedValidation). */
export function renderReviewListModal(result) {
    const items = reviewListModalItems(result);
    if (!items.length) return '<p class="empty-state">No flagged validation items.</p>';
    return items.map(renderReviewListItem).join('');
}

export function closeReviewListModal() {
    const modal = document.getElementById('reviewListModal');
    if (modal) modal.classList.remove('active');
}

export function openReviewListModal(result) {
    const modal = document.getElementById('reviewListModal');
    const body = document.getElementById('reviewListModalBody');
    if (!modal || !body) return false;
    bindReviewListModal();
    body.innerHTML = renderReviewListModal(result);
    modal.classList.add('active');
    return true;
}

/** Scroll to the matching VALIDATION panel row and flash it (P12 locate pattern). */
export function locateValidationRow(index) {
    const host = document.getElementById('contentValidation');
    const rowEl = host
        ? host.querySelector(`.kie-validation-row[data-validation-index="${Number(index)}"]`)
        : null;
    if (!rowEl) return false;
    const panel = document.getElementById('kieValidationPanel');
    if (panel) panel.classList.remove('hidden');
    if (typeof rowEl.scrollIntoView === 'function') {
        rowEl.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }
    rowEl.classList.remove('kie-validation-row--flash');
    void rowEl.getBoundingClientRect();
    rowEl.classList.add('kie-validation-row--flash');
    window.setTimeout(() => rowEl.classList.remove('kie-validation-row--flash'), 2000);
    return true;
}

function bindReviewListModal() {
    const modal = document.getElementById('reviewListModal');
    if (!modal || modal.dataset.bound === '1') return;
    modal.dataset.bound = '1';
    modal.addEventListener('click', (event) => {
        if (event.target === modal) closeReviewListModal();
    });
    const closeBtn = document.getElementById('reviewListModalCloseBtn');
    if (closeBtn) closeBtn.addEventListener('click', closeReviewListModal);
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') closeReviewListModal();
    });
    const body = document.getElementById('reviewListModalBody');
    if (body) {
        body.addEventListener('click', (event) => {
            const item = event.target.closest('.review-list-item[data-validation-index]');
            if (!item) return;
            locateValidationRow(Number(item.dataset.validationIndex));
        });
    }
}

function bindReviewListButton() {
    const reviewBtn = document.getElementById('btnReviewList');
    if (!reviewBtn || reviewBtn.dataset.bound === '1') return;
    reviewBtn.dataset.bound = '1';
    reviewBtn.addEventListener('click', () => {
        if (countFlaggedValidation(lastValidationResult || {}) === 0) return;
        openReviewListModal(lastValidationResult || {});
    });
}

/** Update the VALIDATION panel + Review List (N flagged) count. */
export function updateContentValidation(result) {
    const panel = document.getElementById('kieValidationPanel');
    const host = document.getElementById('contentValidation');
    if (!host) return;

    lastValidationResult = result && typeof result === 'object' ? result : {};
    bindReviewListButton();
    bindReviewListModal();

    const flagged = countFlaggedValidation(result);
    const reviewBtn = document.getElementById('btnReviewList');
    if (reviewBtn) {
        // P8 (pack-polish): N>0 -> warning state (yellow bg/border) with the count
        // bolded; N=0 keeps the plain disabled gray. textContent stays identical.
        reviewBtn.innerHTML = flagged > 0
            ? `Review List (<strong>${flagged}</strong> flagged)`
            : `Review List (${flagged} flagged)`;
        reviewBtn.disabled = flagged === 0;
        reviewBtn.classList.toggle('kie-review-btn--warn', flagged > 0);
    }

    const rows = validationList(result);
    if (!rows.length) {
        host.innerHTML = '';
        if (panel) panel.classList.add('hidden');
        return;
    }

    host.innerHTML = rows.map((row, index) => renderValidationRow(row, index)).join('');
    if (panel) panel.classList.remove('hidden');
}
