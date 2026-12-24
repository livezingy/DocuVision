/**
 * P-KIE-P2b unit tests (pack-p2b-v1): overlay field-box styling + locate.
 *
 * P14: field boxes with no real confidence render NEUTRAL GRAY. Regression
 * guard for the Number(null)=0 coercion bug -- the old code coerced null to
 * 0 (finite), fell into the <0.6 band and painted every no-conf qwen box
 * "low-confidence red" while the right panel showed a neutral dash.
 * P12: the card-side locate button target scrolls the preview to the box
 * and flashes it (reusing the highlightResultItem active-class mechanism).
 *
 * Uses jsdom (vitest's default browser-like environment) to simulate the DOM.
 */
import { describe, it, expect } from 'vitest';
import { getFieldAnnotationStyle, fieldConfidence } from '../../modules/overlay-render.js';

describe('getFieldAnnotationStyle P14 gray for missing confidence', () => {
    it('null confidence -> neutral gray (regression: Number(null)=0 must not hit the red band)', () => {
        const style = getFieldAnnotationStyle({ value: '$110', confidence: null, presence: 'present' });
        expect(style.stroke).toBe('#6b7280');
        expect(style.dashed).toBe(false);
        expect(style.stroke).not.toBe('#f43f5e');
        // F1: shared reader must keep null for tooltip (no fake 0.0%).
        expect(fieldConfidence({ confidence: null })).toBeNull();
        expect(fieldConfidence({ confidence: '' })).toBeNull();
        expect(fieldConfidence({ confidence: 'high' })).toBeNull();
    });

    it('undefined confidence -> neutral gray', () => {
        expect(getFieldAnnotationStyle({ value: '$110', presence: 'present' }).stroke).toBe('#6b7280');
    });

    it('non-numeric confidence -> neutral gray', () => {
        expect(getFieldAnnotationStyle({ value: '$110', confidence: 'high', presence: 'present' }).stroke).toBe('#6b7280');
    });

    it('real confidence keeps the A.3 bands: >=0.9 green, >=0.6 orange, <0.6 red', () => {
        expect(getFieldAnnotationStyle({ confidence: 0.95, presence: 'present' }).stroke).toBe('#22c55e');
        expect(getFieldAnnotationStyle({ confidence: 0.7, presence: 'present' }).stroke).toBe('#f59e0b');
        expect(getFieldAnnotationStyle({ confidence: 0.3, presence: 'present' }).stroke).toBe('#f43f5e');
        expect(getFieldAnnotationStyle({ confidence: 0, presence: 'present' }).stroke).toBe('#f43f5e');
        // F1: real confidence survives the shared reader for tooltip percent.
        expect(fieldConfidence({ confidence: 0.95 }) * 100).toBe(95);
        expect(fieldConfidence({ confidence: 0 })).toBe(0);
    });

    it('uncertain keeps the yellow dashed style; not_present never draws', () => {
        const uncertain = getFieldAnnotationStyle({ confidence: null, presence: 'uncertain' });
        expect(uncertain.stroke).toBe('#f59e0b');
        expect(uncertain.dashed).toBe(true);
        expect(getFieldAnnotationStyle({ confidence: null, presence: 'not_present' })).toBeNull();
    });
});
