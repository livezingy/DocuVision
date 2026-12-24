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

/** Module init hook (F6 assembly completeness); binds the footer bridge button. */
export function initResultPanelsValidation(deps = {}) {
    if (deps && typeof deps === 'object') {
        bindReviewListButton();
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
export function renderValidationRow(row) {
    const item = (row && typeof row === 'object') ? row : {};
    const passed = item.passed === true;
    const markClass = passed ? 'pass' : 'fail';
    let html = `<div class="kie-validation-row kie-validation-row--${markClass}">`;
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

function bindReviewListButton() {
    const reviewBtn = document.getElementById('btnReviewList');
    if (!reviewBtn || reviewBtn.dataset.bound === '1') return;
    reviewBtn.dataset.bound = '1';
    reviewBtn.addEventListener('click', () => {
        const reviewsTab = document.querySelector('.nav-tab[data-tab="reviews"]');
        if (reviewsTab) reviewsTab.click();
    });
}

/** Update the VALIDATION panel + Review List (N flagged) count. */
export function updateContentValidation(result) {
    const panel = document.getElementById('kieValidationPanel');
    const host = document.getElementById('contentValidation');
    if (!host) return;

    bindReviewListButton();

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

    host.innerHTML = rows.map(renderValidationRow).join('');
    if (panel) panel.classList.remove('hidden');
}
