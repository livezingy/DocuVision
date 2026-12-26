/**
 * P-KIE-P2 F2 unit tests: conservation validation panel.
 * Covers: data extraction/count, ✓/✗ row rendering (failed rows expand lhs/rhs + note),
 * panel visibility, Review List (N flagged) count/disabled state and the HITL bridge.
 */
import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest';
import {
    initResultPanelsValidation,
    validationList,
    countFlaggedValidation,
    renderValidationRow,
    updateContentValidation,
    reviewListModalItems,
    renderReviewListModal,
    openReviewListModal,
    closeReviewListModal,
    locateValidationRow,
} from '../../modules/result-panels/validation.js';

function makeConservation() {
    return [
        { equation: 'subtotal == Σ items.amount', lhs: 100, rhs: 100, passed: true },
        { equation: 'total == subtotal + tax_total', lhs: 110, rhs: 120, passed: false, note: 'tax mismatch' },
    ];
}

function setupValidationDom() {
    document.body.innerHTML = `
      <div class="modal" id="reviewListModal">
        <div class="modal-header">
          <button class="modal-close" id="reviewListModalCloseBtn" type="button">x</button>
        </div>
        <div class="modal-body"><div class="review-list" id="reviewListModalBody"></div></div>
      </div>
      <div class="kie-panel hidden" id="kieValidationPanel"><div id="contentValidation"></div></div>
      <button id="btnReviewList" disabled>Review List (0 flagged)</button>`;
}

describe('validation data helpers', () => {
    it('validationList returns [] when node missing or not an array', () => {
        expect(validationList({})).toEqual([]);
        expect(validationList({ validation_conservation: null })).toEqual([]);
        expect(validationList({ validation_conservation: 'x' })).toEqual([]);
    });

    it('validationList falls back across the three shapes (P1 pack-polish)', () => {
        const rows = makeConservation();
        // shape 2: task-result real shape (kie.py:359 key)
        expect(validationList({ kie_validation_conservation: rows })).toEqual(rows);
        // shape 3: metadata.validation_conservation
        expect(validationList({ metadata: { validation_conservation: rows } })).toEqual(rows);
        // shape 1 wins when present (envelope top-level)
        const top = [{ equation: 'top', passed: true }];
        expect(validationList({ validation_conservation: top, kie_validation_conservation: rows })).toEqual(top);
        // all shapes missing/empty -> []
        expect(validationList({ metadata: {} })).toEqual([]);
        expect(validationList({ kie_validation_conservation: 'x', metadata: { validation_conservation: null } })).toEqual([]);
    });

    it('countFlaggedValidation counts only passed === false rows', () => {
        expect(countFlaggedValidation({ validation_conservation: makeConservation() })).toBe(1);
        expect(countFlaggedValidation({ validation_conservation: [{ passed: true }, { passed: false }, { passed: false }] })).toBe(2);
    });
});

describe('renderValidationRow', () => {
    it('passing row shows a green check and no detail block', () => {
        const html = renderValidationRow({ equation: 'total == subtotal + tax_total', passed: true });
        expect(html).toContain('✓');
        expect(html).toContain('kie-validation-row--pass');
        expect(html).not.toContain('kie-validation-detail');
    });

    it('failing row shows a red cross plus lhs/rhs and note', () => {
        const html = renderValidationRow({ equation: 'total == subtotal + tax_total', lhs: 110, rhs: 120, passed: false, note: 'tax mismatch' });
        expect(html).toContain('✗');
        expect(html).toContain('kie-validation-row--fail');
        expect(html).toContain('lhs: 110');
        expect(html).toContain('rhs: 120');
        expect(html).toContain('tax mismatch');
    });

    it('escapes HTML in equation text', () => {
        const html = renderValidationRow({ equation: '<script>x</script> == 1', passed: true });
        expect(html).toContain('&lt;script&gt;');
        expect(html).not.toContain('<script>x</script>');
    });
});

describe('updateContentValidation DOM', () => {
    beforeEach(setupValidationDom);

    it('missing/empty conservation hides the panel and disables Review List', () => {
        updateContentValidation({});
        expect(document.getElementById('kieValidationPanel').classList.contains('hidden')).toBe(true);
        const btn = document.getElementById('btnReviewList');
        expect(btn.disabled).toBe(true);
        expect(btn.textContent).toBe('Review List (0 flagged)');
    });

    it('renders rows and shows the panel when conservation is present', () => {
        updateContentValidation({ validation_conservation: makeConservation() });
        expect(document.getElementById('kieValidationPanel').classList.contains('hidden')).toBe(false);
        expect(document.querySelectorAll('#contentValidation .kie-validation-row')).toHaveLength(2);
        expect(document.getElementById('contentValidation').textContent).toContain('tax mismatch');
    });

    it('Review List button label/disabled tracks the flagged count', () => {
        updateContentValidation({ validation_conservation: makeConservation() });
        let btn = document.getElementById('btnReviewList');
        expect(btn.textContent).toBe('Review List (1 flagged)');
        expect(btn.disabled).toBe(false);

        updateContentValidation({ validation_conservation: [{ equation: 'ok', passed: true }] });
        btn = document.getElementById('btnReviewList');
        expect(btn.textContent).toBe('Review List (0 flagged)');
        expect(btn.disabled).toBe(true);
    });

    it('P8 warning state: flagged>0 -> warn class + bolded count', () => {
        updateContentValidation({ validation_conservation: makeConservation() });
        const btn = document.getElementById('btnReviewList');
        expect(btn.classList.contains('kie-review-btn--warn')).toBe(true);
        expect(btn.querySelector('strong')?.textContent).toBe('1');
        expect(btn.textContent).toBe('Review List (1 flagged)');
    });

    it('P8 plain state: flagged=0 -> no warn class, no bold', () => {
        updateContentValidation({ validation_conservation: [{ equation: 'ok', passed: true }] });
        const btn = document.getElementById('btnReviewList');
        expect(btn.classList.contains('kie-review-btn--warn')).toBe(false);
        expect(btn.querySelector('strong')).toBeNull();
    });

    it('clicking Review List opens the read-only Review List modal (W1)', () => {
        updateContentValidation({ validation_conservation: makeConservation() });
        const modal = document.getElementById('reviewListModal');
        expect(modal.classList.contains('active')).toBe(false);
        document.getElementById('btnReviewList').click();
        expect(modal.classList.contains('active')).toBe(true);
    });

    it('initResultPanelsValidation binds the Review List button and modal (W1)', () => {
        initResultPanelsValidation({});
        expect(document.getElementById('btnReviewList').dataset.bound).toBe('1');
        expect(document.getElementById('reviewListModal').dataset.bound).toBe('1');
    });
});

describe('review list modal (W1)', () => {
    beforeEach(setupValidationDom);
    afterEach(() => {
        vi.useRealTimers();
    });

    it('renders one item per flagged row across the three data shapes (same-source assertion)', () => {
        const rows = [
            { equation: 'ok == ok', lhs: 1, rhs: 1, passed: true },
            { equation: 'total == subtotal + tax', lhs: 110, rhs: 120, passed: false, note: 'tax mismatch' },
            { equation: 'qty == sum(items.qty)', lhs: 2, rhs: 3, passed: false, note: 'qty missing' },
        ];
        for (const result of [
            { validation_conservation: rows },
            { kie_validation_conservation: rows },
            { metadata: { validation_conservation: rows } },
        ]) {
            expect(reviewListModalItems(result)).toHaveLength(countFlaggedValidation(result));
            expect(reviewListModalItems(result)).toHaveLength(2);
        }
        const html = renderReviewListModal({ validation_conservation: rows });
        expect(html.match(/class="review-list-item"/g)).toHaveLength(2);
        expect(html).toContain('total == subtotal + tax');
        expect(html).toContain('lhs: 110');
        expect(html).toContain('rhs: 120');
        expect(html).toContain('tax mismatch');
        expect(html).toContain('qty missing');
        expect(html).not.toContain('ok == ok');
    });

    it('is a read-only list: only item buttons, no inputs or editable hosts', () => {
        updateContentValidation({ validation_conservation: makeConservation() });
        document.getElementById('btnReviewList').click();
        const body = document.getElementById('reviewListModalBody');
        expect(body.querySelectorAll('.review-list-item')).toHaveLength(1);
        expect(body.querySelectorAll('input, textarea, select, [contenteditable]')).toHaveLength(0);
        expect(body.querySelector('.review-list-item').getAttribute('type')).toBe('button');
    });

    it('shows the explicit empty state when nothing is flagged', () => {
        expect(renderReviewListModal({})).toContain('No flagged validation items.');
        expect(renderReviewListModal({ validation_conservation: [{ equation: 'ok', passed: true }] }))
            .toContain('No flagged validation items.');
    });

    it('escapes equation and note HTML in modal items', () => {
        const html = renderReviewListModal({
            validation_conservation: [
                { equation: '<img src=x onerror=alert(1)>', lhs: 1, rhs: 2, passed: false, note: '<b>bad</b>' },
            ],
        });
        expect(html).toContain('&lt;img src=x onerror=alert(1)&gt;');
        expect(html).toContain('&lt;b&gt;bad&lt;/b&gt;');
        expect(html).not.toContain('<img src=x');
        expect(html).not.toContain('<b>bad</b>');
    });

    it('clicking a flagged item locates and flashes the matching validation panel row', () => {
        vi.useFakeTimers();
        updateContentValidation({ validation_conservation: makeConservation() });
        document.getElementById('btnReviewList').click();
        const item = document.querySelector('#reviewListModalBody .review-list-item');
        expect(item.dataset.validationIndex).toBe('1');
        item.click();
        const rows = document.querySelectorAll('#contentValidation .kie-validation-row');
        expect(rows[0].classList.contains('kie-validation-row--flash')).toBe(false);
        expect(rows[1].classList.contains('kie-validation-row--flash')).toBe(true);
        expect(document.getElementById('kieValidationPanel').classList.contains('hidden')).toBe(false);
        vi.advanceTimersByTime(2000);
        expect(rows[1].classList.contains('kie-validation-row--flash')).toBe(false);
    });

    it('locateValidationRow returns false when the target row is absent', () => {
        expect(locateValidationRow(3)).toBe(false);
    });

    it('openReviewListModal returns false when the modal host is missing', () => {
        document.body.innerHTML = '';
        expect(openReviewListModal({})).toBe(false);
    });

    it('close channels: close button, backdrop click and Escape all dismiss the modal', () => {
        const modal = document.getElementById('reviewListModal');
        openReviewListModal({ validation_conservation: makeConservation() });
        expect(modal.classList.contains('active')).toBe(true);
        document.getElementById('reviewListModalCloseBtn').click();
        expect(modal.classList.contains('active')).toBe(false);

        openReviewListModal({ validation_conservation: makeConservation() });
        modal.click();
        expect(modal.classList.contains('active')).toBe(false);

        openReviewListModal({ validation_conservation: makeConservation() });
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
        expect(modal.classList.contains('active')).toBe(false);

        openReviewListModal({ validation_conservation: makeConservation() });
        closeReviewListModal();
        expect(modal.classList.contains('active')).toBe(false);
    });
});
