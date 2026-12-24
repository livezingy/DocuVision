/**
 * v1.9 S1 (P-007, plan B) - renderQualityPanelPro KIE gating, 4 states.
 *
 * Judgment is split in two (2026-09-20 adjudication, see docs/architecture/v1.9-roadmap.md S1):
 * - summary lines (`Field fill rate` / `KIE fields`, P10 pack-p2b-v1: the value is
 *   the fill-rate heuristic, no longer labeled "confidence") gate on
 *   `kie_confidence_source != ""`, which the orchestrator guarantees non-empty only
 *   on attempted && succeeded - failure paths (runtime_error / skipped_doc_type,
 *   all attempted=True) must not show "0%";
 * - KIE warning blocks (kie_error_message / kie_production_reason) gate on kieAttempted -
 *   failure / skip reasons are useful, non-KIE layout tasks show no KIE meta at all.
 *
 * Uses jsdom (vitest's default browser-like environment) to simulate the DOM.
 */
import { beforeEach, describe, it, expect } from 'vitest';
import { renderQualityPanelPro } from '../../modules/result-panels/quality.js';

function setupDOM() {
    document.body.innerHTML = `<div id="qualityPanel" class="hidden"></div>`;
}

function makeResult(quality, extra = {}) {
    return { view: { tables: [] }, quality, ...extra };
}

describe('renderQualityPanelPro KIE gating (P-007)', () => {
    beforeEach(setupDOM);

    it('layout task (KIE never attempted): no KIE lines, panel hidden', () => {
        const panel = document.getElementById('qualityPanel');
        renderQualityPanelPro(makeResult({
            kie_attempted: false,
            kie_stage: '',
            kie_confidence_source: '',
            kie_confidence_avg: 0.0,
            kie_fields_count: 0,
        }));
        expect(panel.classList.contains('hidden')).toBe(true);
        expect(panel.textContent).not.toContain('Field fill rate');
        expect(panel.textContent).not.toContain('KIE fields');
    });

    it('KIE task completed: summary shows confidence + fields', () => {
        const panel = document.getElementById('qualityPanel');
        renderQualityPanelPro(makeResult({
            kie_attempted: true,
            kie_stage: 'completed',
            kie_confidence_source: 'qwen2.5-vl',
            kie_confidence_avg: 0.873,
            kie_fields_count: 12,
            kie_production_hit: true,
        }));
        expect(panel.classList.contains('hidden')).toBe(false);
        expect(panel.textContent).toContain('Field fill rate: 87%');
        expect(panel.textContent).toContain('KIE fields: 12');
    });

    it('P2 (pack-polish): enhanced v2 result renders three stat pills instead of the text line', () => {
        const panel = document.getElementById('qualityPanel');
        renderQualityPanelPro(makeResult({
            kie_attempted: true,
            kie_stage: 'completed',
            kie_confidence_source: 'qwen2.5-vl',
            kie_confidence_avg: 0.873,
            kie_fields_count: 5,
        }, {
            view: {
                tables: [],
                fields_v2: {
                    schema_version: 2,
                    doc_type: 'invoice',
                    fields: {
                        total: { value: '$110', confidence: 0.95, presence: 'present' },
                        invoice_number: { value: 'INV-100', confidence: 0.7, presence: 'present' },
                        payment_terms: { value: '', confidence: 0, presence: 'not_present' },
                        items: { value: [{ description: { value: 'W', presence: 'present' } }], presence: 'present' },
                    },
                },
            },
        }));
        expect(panel.classList.contains('hidden')).toBe(false);
        expect(panel.textContent).toContain('2 present');
        expect(panel.textContent).toContain('1 not present');
        // mean = (0.95 + 0.7) / 2 = 0.825 -> 83%
        expect(panel.textContent).toContain('mean conf 83%');
        expect(panel.textContent).toContain('3 fields'); // top-level scalar fields, items excluded
        expect(panel.textContent).not.toContain('Field fill rate:');
        expect(panel.querySelector('.kie-stat-pill--cyan')).not.toBeNull();
    });

    it('KIE runtime_error: no summary lines but the warning block stays', () => {
        const panel = document.getElementById('qualityPanel');
        renderQualityPanelPro(makeResult({
            kie_attempted: true,
            kie_stage: 'runtime_error',
            kie_confidence_source: '',
            kie_confidence_avg: 0.0,
            kie_fields_count: 0,
            kie_error_message: 'KIE engine failed: model load error',
        }));
        expect(panel.classList.contains('hidden')).toBe(false);
        expect(panel.textContent).not.toContain('Field fill rate');
        expect(panel.textContent).not.toContain('KIE fields');
        expect(panel.textContent).toContain('kie_error');
        expect(panel.textContent).toContain('KIE engine failed: model load error');
    });

    it('KIE skipped_doc_type: no summary lines but the warning block stays', () => {
        const panel = document.getElementById('qualityPanel');
        renderQualityPanelPro(makeResult({
            kie_attempted: true,
            kie_stage: 'skipped_doc_type',
            kie_confidence_source: '',
            kie_confidence_avg: 0.0,
            kie_fields_count: 0,
            kie_error_message: 'Document type is not KIE-eligible',
        }));
        expect(panel.classList.contains('hidden')).toBe(false);
        expect(panel.textContent).not.toContain('Field fill rate');
        expect(panel.textContent).not.toContain('KIE fields');
        expect(panel.textContent).toContain('kie_error');
        expect(panel.textContent).toContain('Document type is not KIE-eligible');
    });
});

describe('renderQualityPanelPro P3 summary host', () => {
    it('enhanced stat pills render into #kieSummaryHost, not the result-header panel', () => {
        document.body.innerHTML = '<div id="qualityPanel" class="hidden"></div><div id="kieSummaryHost"></div>';
        renderQualityPanelPro(makeResult({
            kie_attempted: true,
            kie_stage: 'completed',
            kie_confidence_source: 'qwen2.5-vl',
            kie_confidence_avg: 0.873,
            kie_fields_count: 3,
        }, {
            view: {
                tables: [],
                fields_v2: {
                    schema_version: 2,
                    doc_type: 'invoice',
                    fields: {
                        total: { value: '$110', confidence: 0.95, presence: 'present' },
                        invoice_number: { value: 'INV-100', confidence: 0.7, presence: 'present' },
                        payment_terms: { value: '', confidence: 0, presence: 'not_present' },
                    },
                },
            },
        }));
        const host = document.getElementById('kieSummaryHost');
        expect(host.textContent).toContain('2 present');
        expect(host.textContent).toContain('1 not present');
        expect(host.textContent).toContain('mean conf 83%');
        expect(host.querySelector('.kie-stat-pill--cyan')).not.toBeNull();
        const panel = document.getElementById('qualityPanel');
        expect(panel.classList.contains('hidden')).toBe(true);
        expect(panel.textContent).not.toContain('2 present');
    });
});
