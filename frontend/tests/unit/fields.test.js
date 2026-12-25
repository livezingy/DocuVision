/**
 * P-KIE-P2 F1 unit tests: enhanced KIE fields panel (fields_v2 apparatus).
 * Covers: three-state badges / threshold boundaries, degraded matrix, per-domain
 * opt-in, hardcoded schema order, LINE ITEMS columns + yellow dot, DOM update and
 * the field-card -> overlay highlight linkage.
 */
import { beforeEach, describe, it, expect, vi } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
    FIELD_CONF_HIGH,
    FIELD_CONF_LOW,
    INVOICE_FIELD_ORDER,
    RECEIPT_FIELD_ORDER,
    INVOICE_LINE_COLUMNS,
    RECEIPT_LINE_COLUMNS,
    FIELD_LABELS,
    isEnhancedFieldsResult,
    orderedFieldNames,
    lineColumnsForDocType,
    describeFieldState,
    renderFieldCard,
    renderLineItems,
    aggregateFieldStats,
    fieldLabelFor,
    initResultPanelsFields,
    setRightPanelMode,
    updateContentFields,
    otherDetectedTables,
    renderOtherTables,
    updateOtherTables,
} from '../../modules/result-panels/fields.js';

const here = path.dirname(fileURLToPath(import.meta.url));
const modulesDir = path.resolve(here, '..', '..', 'modules');

function makeInvoiceResult() {
    return {
        view: {
            fields_v2: {
                schema_version: 2,
                doc_type: 'invoice',
                fields: {
                    total: { value: '$110.00', confidence: 0.95, presence: 'present', bbox: null },
                    invoice_number: { value: 'INV-100', confidence: 0.6, presence: 'present', bbox: null },
                    payment_terms: { value: '', confidence: 0, presence: 'not_present', bbox: null },
                    tax_total: { value: '$10.00', confidence: 0.59, presence: 'present', bbox: null },
                    uncertain_field: { value: 'maybe', confidence: 0.5, presence: 'uncertain', bbox: null },
                    items: {
                        value: [
                            { description: { value: 'Widget', confidence: 0.9, presence: 'present' }, amount: { value: '$100', confidence: 0.9, presence: 'present' } },
                            { description: { value: 'Gadget', confidence: 0.9, presence: 'present' }, amount: { value: '$10', confidence: 0.9, presence: 'present' } },
                        ],
                        confidence: null,
                        presence: 'present',
                        bbox: null,
                    },
                },
            },
        },
        quality: { kie_items_count: 2 },
    };
}

function setupFieldsDom() {
    document.body.innerHTML = `
      <button class="content-sub-tab" data-content="fields" id="tabBtnFields"></button>
      <div class="content-view" id="contentFieldsView">
        <div class="kie-meta-line" id="contentFieldsMeta"></div>
        <div class="kie-fields-grid" id="contentFieldsList"><div class="kie-field-card">legacy</div></div>
        <div class="kie-v2-panels hidden" id="kieV2Panels">
          <div class="kie-fields-v2" id="contentFieldsV2"></div>
          <div class="kie-line-items" id="contentLineItems"></div>
          <section class="kie-panel hidden" id="kieOtherTablesPanel">
            <div class="kie-other-tables" id="kieOtherTables"></div>
          </section>
        </div>
      </div>`;
}

describe('field state bands (A.5)', () => {
    it('present high confidence >= 0.9 -> green pill with percent', () => {
        const state = describeFieldState({ presence: 'present', confidence: FIELD_CONF_HIGH });
        expect(state.badgeClass).toBe('green');
        expect(state.badgeText).toBe('90%');
        expect(describeFieldState({ confidence: 0.95 }).badgeClass).toBe('green');
    });

    it('present medium confidence 0.6..0.9 -> yellow pill', () => {
        expect(describeFieldState({ presence: 'present', confidence: 0.89 }).badgeClass).toBe('yellow');
        expect(describeFieldState({ presence: 'present', confidence: FIELD_CONF_LOW }).badgeClass).toBe('yellow');
    });

    it('present low confidence < 0.6 -> red pill', () => {
        expect(describeFieldState({ presence: 'present', confidence: 0.59 }).badgeClass).toBe('red');
    });

    it('not_present -> gray pill + dashed card + tooltip', () => {
        const state = describeFieldState({ presence: 'not_present', confidence: 0 });
        expect(state.badgeClass).toBe('gray');
        expect(state.badgeText).toBe('NOT PRESENT');
        expect(state.cardClass).toBe('not-present');
        expect(state.tooltip).toBe('document has no such field');
    });

    it('uncertain -> yellow pill + yellow border card + LOW CONFIDENCE', () => {
        const state = describeFieldState({ presence: 'uncertain', confidence: 0.5 });
        expect(state.badgeClass).toBe('yellow');
        expect(state.cardClass).toBe('uncertain');
        expect(state.note).toBe('LOW CONFIDENCE');
    });

    it('present with null confidence -> neutral placeholder pill', () => {
        const state = describeFieldState({ presence: 'present', confidence: null });
        expect(state.badgeClass).toBe('neutral');
        expect(state.badgeText).toBe('—');
    });
});

describe('renderFieldCard', () => {
    it('renders friendly label (P7) and green badge for a high-confidence field', () => {
        const html = renderFieldCard('invoice_number', { value: 'INV-100', confidence: 0.95, presence: 'present' }, 3, 'invoice');
        expect(html).toContain('Invoice Number');
        expect(html).not.toContain('INVOICE_NUMBER');
        expect(html).toContain('INV-100');
        expect(html).toContain('kie-field-badge--green');
        expect(html).toContain('data-field-index="3"');
    });

    it('falls back to the raw name when no docType is given (legacy call sites)', () => {
        const html = renderFieldCard('invoice_number', { value: 'INV-100', confidence: 0.95, presence: 'present' }, 3);
        expect(html).toContain('invoice_number');
    });

    it('renders not_present card with the full tooltip and state note', () => {
        const html = renderFieldCard('payment_terms', { value: '', confidence: 0, presence: 'not_present' }, 2);
        expect(html).toContain('kie-field-card--not-present');
        expect(html).toContain('title="document has no such field"');
        expect(html).toContain('NOT PRESENT');
    });

    it('escapes HTML in field values', () => {
        const html = renderFieldCard('seller_name', { value: '<b>Acme</b>', confidence: 0.95, presence: 'present' }, 0);
        expect(html).toContain('&lt;b&gt;Acme&lt;/b&gt;');
        expect(html).not.toContain('<b>Acme</b>');
    });

    // P12 (pack-p2b-v1): ⊙ locate button only on present fields whose bbox
    // carries regions; bbox-less / not_present fields render without it.
    it('renders the locate button for a present field with bbox regions (P12)', () => {
        const field = {
            value: 'INV-100', confidence: 0.95, presence: 'present',
            bbox: { regions: [{ pageNumber: 1, polygon: [0, 0, 10, 10] }] },
        };
        const html = renderFieldCard('invoice_number', field, 3, 'invoice');
        expect(html).toContain('kie-field-locate');
        expect(html).toContain('data-locate-index="3"');
        expect(html).toContain('Locate in preview');
    });

    it('renders no locate button for a present field without bbox (P12)', () => {
        const html = renderFieldCard('invoice_number', { value: 'INV-100', confidence: 0.95, presence: 'present' }, 3, 'invoice');
        expect(html).not.toContain('kie-field-locate');
    });

    it('renders no locate button for a not_present field even with bbox (P12)', () => {
        const field = {
            value: '', confidence: 0, presence: 'not_present',
            bbox: { regions: [{ pageNumber: 1, polygon: [0, 0, 10, 10] }] },
        };
        const html = renderFieldCard('payment_terms', field, 2);
        expect(html).not.toContain('kie-field-locate');
    });

    it('locate button click scrolls to and flashes the overlay box (P12)', () => {
        const scrollSpy = vi.fn();
        const highlightSpy = vi.fn();
        Element.prototype.scrollIntoView = scrollSpy;
        initResultPanelsFields({ highlightResultItem: highlightSpy });
        document.body.innerHTML = `
          <button class="content-sub-tab" data-content="fields" id="tabBtnFields"></button>
          <div class="content-view" id="contentFieldsView">
            <div class="kie-meta-line" id="contentFieldsMeta"></div>
            <div class="kie-fields-grid" id="contentFieldsList"></div>
            <div class="kie-v2-panels hidden" id="kieV2Panels">
              <div class="kie-fields-v2" id="contentFieldsV2"></div>
              <div class="kie-line-items" id="contentLineItems"></div>
            </div>
          </div>
          <svg id="annotationSvgOverlay">
            <rect class="svg-annotation svg-field-annotation" data-element-type="field" data-element-index="0"></rect>
          </svg>`;
        const result = makeInvoiceResult();
        result.view.fields_v2.fields = {
            invoice_number: {
                value: 'INV-100', confidence: 0.95, presence: 'present',
                bbox: { regions: [{ pageNumber: 1, polygon: [0, 0, 10, 10] }] },
            },
        };
        updateContentFields(result);
        const btn = document.querySelector('.kie-field-locate[data-locate-index="0"]');
        expect(btn).not.toBeNull();
        btn.click();
        const rect = document.querySelector('.svg-field-annotation[data-element-index="0"]');
        expect(highlightSpy).toHaveBeenCalledWith('field', '0');
        expect(scrollSpy).toHaveBeenCalled();
        expect(rect.classList.contains('svg-field-flash')).toBe(true);
    });
});

describe('field order and opt-in (A.6 matrix)', () => {
    it('invoice schema order is hardcoded (invoice_number first, items excluded)', () => {
        expect(INVOICE_FIELD_ORDER[0]).toBe('invoice_number');
        const names = orderedFieldNames({
            total: {}, items: {}, invoice_number: {}, extra_custom: {},
        }, 'invoice');
        expect(names[0]).toBe('invoice_number');
        expect(names).not.toContain('items');
        expect(names[names.length - 1]).toBe('extra_custom');
    });

    it('receipt schema order is hardcoded (receipt_number first)', () => {
        expect(RECEIPT_FIELD_ORDER[0]).toBe('receipt_number');
        const names = orderedFieldNames({ salesperson: {}, receipt_number: {}, items: {} }, 'receipt');
        expect(names).toEqual(['receipt_number', 'salesperson']);
    });

    it('enhanced applies only to schema_version 2 invoice/receipt; old + other domains degrade', () => {
        // 1) new v2 invoice task
        expect(isEnhancedFieldsResult(makeInvoiceResult())).toBe(true);
        // 2) old task: no fields_v2
        expect(isEnhancedFieldsResult({ view: { fields: { total: '$1' } } })).toBe(false);
        // 3) schema_version mismatch
        expect(isEnhancedFieldsResult({ view: { fields_v2: { schema_version: 1, doc_type: 'invoice', fields: {} } } })).toBe(false);
        // 4) non-invoice/receipt domain (per-domain opt-in)
        expect(isEnhancedFieldsResult({ view: { fields_v2: { schema_version: 2, doc_type: 'id_card', fields: {} } } })).toBe(false);
        // enhanced field with missing bbox (backfill failure) still renders as enhanced card
        const withNullBbox = makeInvoiceResult();
        withNullBbox.view.fields_v2.fields.total.bbox = null;
        expect(isEnhancedFieldsResult(withNullBbox)).toBe(true);
    });

    it('line columns: invoice 6 / receipt 3 in pinned order', () => {
        expect(lineColumnsForDocType('invoice').map((c) => c.label)).toEqual(
            INVOICE_LINE_COLUMNS.map((c) => c.label),
        );
        expect(lineColumnsForDocType('invoice').map((c) => c.key)).toEqual(
            ['description', 'quantity', 'unit', 'unit_price', 'tax', 'amount'],
        );
        expect(lineColumnsForDocType('receipt').map((c) => c.label)).toEqual(
            RECEIPT_LINE_COLUMNS.map((c) => c.label),
        );
        expect(lineColumnsForDocType('receipt').map((c) => c.key)).toEqual(
            ['description', 'quantity', 'total_price'],
        );
    });
});

describe('renderLineItems', () => {
    it('renders invoice columns in order from items.value rows', () => {
        const result = makeInvoiceResult();
        const html = renderLineItems(result.view.fields_v2.fields, 'invoice', result.quality);
        const posDesc = html.indexOf('Description');
        const posAmount = html.indexOf('Amount');
        expect(posDesc).toBeGreaterThan(-1);
        expect(posAmount).toBeGreaterThan(posDesc);
        expect(html).toContain('Widget');
        expect(html).toContain('$100');
    });

    it('renders receipt total-price column order', () => {
        const fields = {
            items: {
                value: [{ description: { value: 'Coffee', presence: 'present' }, total_price: { value: '$5.00', presence: 'present' } }],
                presence: 'present',
            },
        };
        const html = renderLineItems(fields, 'receipt', { kie_items_count: 1 });
        expect(html).toContain('Total Price');
        expect(html).not.toContain('Unit Price');
        expect(html).toContain('Coffee');
    });

    it('adds a yellow dot when rows length differs from quality.kie_items_count', () => {
        const result = makeInvoiceResult();
        const html = renderLineItems(result.view.fields_v2.fields, 'invoice', { kie_items_count: 3 });
        expect(html).toContain('class="kie-line-dot"');
    });

    it('no yellow dot when rows length equals quality.kie_items_count', () => {
        const result = makeInvoiceResult();
        const html = renderLineItems(result.view.fields_v2.fields, 'invoice', result.quality);
        expect(html).not.toContain('class="kie-line-dot"');
    });

    it('empty items -> No line items detected', () => {
        const html = renderLineItems({}, 'invoice', { kie_items_count: 0 });
        expect(html).toContain('No line items detected');
    });
});

describe('updateContentFields DOM', () => {
    beforeEach(setupFieldsDom);

    it('enhanced result renders cards in schema order and swaps panels', () => {
        updateContentFields(makeInvoiceResult());
        expect(document.getElementById('kieV2Panels').classList.contains('hidden')).toBe(false);
        expect(document.getElementById('contentFieldsList').classList.contains('hidden')).toBe(true);
        const cards = document.querySelectorAll('#contentFieldsV2 .kie-field-card[data-field-index]');
        expect(cards).toHaveLength(5);
        expect(cards[0].dataset.fieldName).toBe('invoice_number');
        expect(cards[cards.length - 1].dataset.fieldName).toBe('uncertain_field');
        expect(cards[0].dataset.fieldIndex).toBe('1');
    });

    it('field card click calls injected highlightResultItem(field, object-order index)', () => {
        const spy = vi.fn();
        initResultPanelsFields({ highlightResultItem: spy });
        updateContentFields(makeInvoiceResult());
        const card = document.querySelector('#contentFieldsV2 .kie-field-card[data-field-name="invoice_number"]');
        card.click();
        expect(spy).toHaveBeenCalledWith('field', 1);
        expect(card.classList.contains('kie-field-card-active')).toBe(true);
    });

    it('old v1 result hides enhanced panels and restores the normal grid', () => {
        updateContentFields(makeInvoiceResult());
        updateContentFields({ view: { fields: { total: '$1' } } });
        expect(document.getElementById('kieV2Panels').classList.contains('hidden')).toBe(true);
        expect(document.getElementById('contentFieldsList').classList.contains('hidden')).toBe(false);
        expect(document.getElementById('contentFieldsV2').innerHTML).toBe('');
    });

    it('non-enhanced domain v2 keeps the normal grid (per-domain opt-in)', () => {
        updateContentFields({
            view: { fields_v2: { schema_version: 2, doc_type: 'id_card', fields: { name: { value: 'X', presence: 'present', confidence: 0.9 } } } },
        });
        expect(document.getElementById('kieV2Panels').classList.contains('hidden')).toBe(true);
        expect(document.getElementById('contentFieldsList').classList.contains('hidden')).toBe(false);
    });
});

describe('aggregateFieldStats (P2, B3-aligned)', () => {
    it('counts present/not_present over top-level scalar fields; uncertain only in total', () => {
        const stats = aggregateFieldStats(makeInvoiceResult().view.fields_v2.fields);
        // present: total / invoice_number / tax_total; not_present: payment_terms;
        // uncertain_field counts only toward total; items excluded everywhere.
        expect(stats.present).toBe(3);
        expect(stats.notPresent).toBe(1);
        expect(stats.total).toBe(5);
    });

    it('meanConfidence = arithmetic mean over present fields with numeric confidence', () => {
        const stats = aggregateFieldStats(makeInvoiceResult().view.fields_v2.fields);
        // (0.95 + 0.6 + 0.59) / 3
        expect(stats.meanConfidence).toBeCloseTo((0.95 + 0.6 + 0.59) / 3, 10);
        // uncertain_field.confidence (0.5) must NOT feed the mean.
        expect(stats.meanConfidence).toBeGreaterThan(0.6);
    });

    it('null mean when no present field carries a numeric confidence; empty/absent fields -> zeros', () => {
        const noConf = aggregateFieldStats({
            a: { value: 'x', presence: 'present', confidence: null },
            b: { value: '', presence: 'not_present', confidence: 0 },
        });
        expect(noConf.meanConfidence).toBeNull();
        expect(noConf.present).toBe(1);
        expect(noConf.notPresent).toBe(1);
        expect(aggregateFieldStats(null)).toEqual({ present: 0, notPresent: 0, total: 0, meanConfidence: null });
        expect(aggregateFieldStats({ items: { value: [] } })).toEqual({ present: 0, notPresent: 0, total: 0, meanConfidence: null });
    });
});

describe('FIELD_LABELS / fieldLabelFor (P7)', () => {
    it('domain maps are complete: invoice 23 keys, receipt 14 keys, FIELD_ORDER-aligned', () => {
        expect(Object.keys(FIELD_LABELS.invoice)).toHaveLength(23);
        expect(Object.keys(FIELD_LABELS.receipt)).toHaveLength(14);
        for (const name of INVOICE_FIELD_ORDER) expect(FIELD_LABELS.invoice[name]).toBeTruthy();
        for (const name of RECEIPT_FIELD_ORDER) expect(FIELD_LABELS.receipt[name]).toBeTruthy();
    });

    it('resolves friendly names, then field description, then the raw name', () => {
        expect(fieldLabelFor('invoice_number', 'invoice', {})).toBe('Invoice Number');
        expect(fieldLabelFor('salesperson', 'receipt', {})).toBe('Salesperson');
        expect(fieldLabelFor('merchant_x', 'invoice', { description: 'Custom Desc' })).toBe('Custom Desc');
        expect(fieldLabelFor('merchant_x', 'invoice', { description: '  ' })).toBe('merchant_x');
        expect(fieldLabelFor('merchant_x', 'other_domain', {})).toBe('merchant_x');
    });

    it('updateContentFields renders friendly names on cards (P7 DOM)', () => {
        setupFieldsDom();
        updateContentFields(makeInvoiceResult());
        const card = document.querySelector('#contentFieldsV2 .kie-field-card[data-field-name="invoice_number"]');
        expect(card.textContent).toContain('Invoice Number');
    });
});

describe('P3 setRightPanelMode (enhanced five-segment direct output)', () => {
    function setupRightPanelDom() {
        document.body.innerHTML = `
          <div class="result-main-view active" id="contentView">
            <div class="content-sub-tabs">
              <button class="content-sub-tab active" data-content="text"></button>
              <button class="content-sub-tab" data-content="fields" id="tabBtnFields"></button>
            </div>
            <div class="content-view active" id="contentTextView"></div>
            <div class="content-view" id="contentFieldsView">
              <div class="kie-meta-line" id="contentFieldsMeta"></div>
              <div class="kie-fields-grid hidden" id="contentFieldsList"></div>
              <div class="kie-v2-panels hidden" id="kieV2Panels">
                <div class="kie-fields-v2" id="contentFieldsV2"></div>
                <div class="kie-line-items" id="contentLineItems"></div>
              </div>
            </div>
          </div>`;
    }

    beforeEach(setupRightPanelDom);

    it('enhanced result hides the sub-tab bar and forces the fields view active', () => {
        setRightPanelMode(makeInvoiceResult());
        expect(document.querySelector('.content-sub-tabs').classList.contains('hidden')).toBe(true);
        expect(document.getElementById('contentFieldsView').classList.contains('active')).toBe(true);
        expect(document.getElementById('contentFieldsView').classList.contains('hidden')).toBe(false);
        expect(document.getElementById('contentTextView').classList.contains('active')).toBe(false);
        expect(document.getElementById('tabBtnFields').classList.contains('active')).toBe(true);
    });

    it('non-enhanced result restores the sub-tab bar (legacy tab architecture)', () => {
        setRightPanelMode(makeInvoiceResult());
        setRightPanelMode({ view: { fields: { total: '$1' } } });
        expect(document.querySelector('.content-sub-tabs').classList.contains('hidden')).toBe(false);
    });
});

describe('P3 single judgment source (structural invariant)', () => {
    function readModule(rel) {
        return fs.readFileSync(path.join(modulesDir, rel), 'utf8');
    }

    it('shell/ui.js never imports or re-evaluates isEnhancedFieldsResult', () => {
        expect(readModule('shell/ui.js')).not.toContain('isEnhancedFieldsResult');
    });

    it('fields.js declares both setRightPanelMode and isEnhancedFieldsResult (same-file source)', () => {
        const src = readModule('result-panels/fields.js');
        expect(src).toContain('export function isEnhancedFieldsResult');
        expect(src).toContain('export function setRightPanelMode');
    });
});

describe('Package A: other detected tables (additive section)', () => {
    function withTables() {
        const result = makeInvoiceResult();
        result.tables = [
            {
                id: 'p1_e7',
                data: [
                    ['DATE', 'ITEM CODE', 'DESCRIPTION', 'QTY', 'UM', 'PRICE', 'TAX', 'AMOUNT'],
                    ['3/4/2021', 'A123', 'Consulting Services', '2', 'hours', '$30.00', '$6.00', '$60.00'],
                    ['3/5/2021', 'B456', 'Document Fee', '3', '', '$10.00', '$3.00', '$30.00'],
                ],
            },
            {
                id: 'p1_e8',
                data: [
                    ['SALESPERSON', 'P.O.NUMBER', 'REQUISITIONER'],
                    ['', 'PO-3333', ''],
                ],
            },
        ];
        return result;
    }

    it('excludes the line-items table by header + row count, keeps metadata tables', () => {
        expect(otherDetectedTables(withTables()).map((t) => t.id)).toEqual(['p1_e8']);
        expect(otherDetectedTables(makeInvoiceResult())).toEqual([]);
    });

    it('renders collapsed details with escaped cell data, or empty when N=0', () => {
        const result = withTables();
        result.tables[1].data[1][1] = '<script>PO-3333</script>';
        const html = renderOtherTables(result);
        expect(html).toContain('<details class="kie-other-tables-details">');
        expect(html).toContain('Other Detected Tables (1)');
        expect(html).not.toContain(' open>');
        expect(html).toContain('&lt;script&gt;PO-3333&lt;/script&gt;');
        expect(html).not.toContain('<script>');
        expect(renderOtherTables(makeInvoiceResult())).toBe('');
    });

    it('updateOtherTables toggles panel visibility and clears non-enhanced leftovers', () => {
        setupFieldsDom();
        const panel = document.getElementById('kieOtherTablesPanel');
        const host = document.getElementById('kieOtherTables');
        updateOtherTables(withTables());
        expect(panel.classList.contains('hidden')).toBe(false);
        expect(host.textContent).toContain('Other Detected Tables (1)');
        updateOtherTables(makeInvoiceResult());
        expect(panel.classList.contains('hidden')).toBe(true);
        expect(host.innerHTML).toBe('');
        updateOtherTables({ view: { fields: {} }, tables: withTables().tables });
        expect(panel.classList.contains('hidden')).toBe(true);
    });
});
