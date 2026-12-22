/**
 * P-KIE-P2 F2 unit tests: conservation validation panel.
 * Covers: data extraction/count, ✓/✗ row rendering (failed rows expand lhs/rhs + note),
 * panel visibility, Review List (N flagged) count/disabled state and the HITL bridge.
 */
import { beforeEach, describe, it, expect } from 'vitest';
import {
    initResultPanelsValidation,
    validationList,
    countFlaggedValidation,
    renderValidationRow,
    updateContentValidation,
} from '../../modules/result-panels/validation.js';

function makeConservation() {
    return [
        { equation: 'subtotal == Σ items.amount', lhs: 100, rhs: 100, passed: true },
        { equation: 'total == subtotal + tax_total', lhs: 110, rhs: 120, passed: false, note: 'tax mismatch' },
    ];
}

function setupValidationDom() {
    document.body.innerHTML = `
      <button class="nav-tab" data-tab="reviews" id="reviewsTab">Reviews</button>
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

    it('clicking Review List opens the reviews nav tab (HITL bridge)', () => {
        updateContentValidation({ validation_conservation: makeConservation() });
        let opened = false;
        document.getElementById('reviewsTab').addEventListener('click', () => { opened = true; });
        document.getElementById('btnReviewList').click();
        expect(opened).toBe(true);
    });

    it('initResultPanelsValidation binds the Review List bridge button', () => {
        let opened = false;
        document.getElementById('reviewsTab').addEventListener('click', () => { opened = true; });
        initResultPanelsValidation({});
        const btn = document.getElementById('btnReviewList');
        btn.disabled = false;
        btn.click();
        expect(opened).toBe(true);
    });
});
