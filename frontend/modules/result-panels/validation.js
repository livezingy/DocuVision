/**
 * P-KIE-P2 F2 - conservation validation panel.
 *
 * Data source = envelope top-level validation_conservation:
 *   [{equation, lhs, rhs, passed, note?}]  (B4 output; field_validation.validate_conservation)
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

export function validationList(result) {
    const list = result && result.validation_conservation;
    return Array.isArray(list) ? list : [];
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
        reviewBtn.textContent = `Review List (${flagged} flagged)`;
        reviewBtn.disabled = flagged === 0;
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
