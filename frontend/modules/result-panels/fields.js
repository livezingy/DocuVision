/**
 * P-KIE-P2 F1 - enhanced KIE fields panel (fields_v2 presentation, invoice/receipt opt-in).
 *
 * Module contract mirrors tables/figures (review-05 P1-3):
 *   initResultPanelsFields(deps) / updateContentFields(result) / renderFieldCard(...)
 *
 * Data source = backend 77deeeb real shape (pack 0):
 *   view.fields_v2 = {schema_version:2, doc_type, fields:{name:{value,confidence,presence,bbox}}}
 *   view.fields_v2.fields.items.value = [{col:{value,confidence,presence}}]
 * Row-count yellow dot = fields.items.value.length !== quality.kie_items_count (review-05 P1-4);
 * field order is hardcoded per domain (review-05 P2-1; fields_v2.fields is model-order dict).
 */
import { escapeHtml } from '../utils/dom.js';

export const FIELD_CONF_HIGH = 0.9;
export const FIELD_CONF_LOW = 0.6;
export const ENHANCED_DOC_TYPES = ['invoice', 'receipt'];

export const INVOICE_FIELD_ORDER = [
    'invoice_number', 'invoice_date', 'due_date', 'seller_name', 'seller_address',
    'seller_tax_id', 'buyer_name', 'buyer_address', 'buyer_tax_id', 'currency',
    'subtotal', 'tax_total', 'total', 'amount_due', 'payment_terms', 'purchase_order',
    'previous_unpaid_balance', 'remittance_address', 'billing_address', 'shipping_address',
    'service_address', 'service_start_date', 'service_end_date',
];

export const RECEIPT_FIELD_ORDER = [
    'receipt_number', 'receipt_date', 'merchant_name', 'merchant_address', 'merchant_phone',
    'subtotal', 'tax', 'tip', 'suggested_tip_percent', 'total', 'payment_method',
    'currency', 'transaction_type', 'salesperson',
];

export const INVOICE_LINE_COLUMNS = [
    { key: 'description', label: 'DESCRIPTION' },
    { key: 'quantity', label: 'QTY' },
    { key: 'unit', label: 'UNIT' },
    { key: 'unit_price', label: 'UNIT PRICE' },
    { key: 'tax', label: 'TAX' },
    { key: 'amount', label: 'AMOUNT' },
];

export const RECEIPT_LINE_COLUMNS = [
    { key: 'description', label: 'DESCRIPTION' },
    { key: 'quantity', label: 'QTY' },
    { key: 'total_price', label: 'TOTAL PRICE' },
];

let highlightResultItem = function () {};

/** Wire the D10 overlay linkage (app.js assembly). */
export function initResultPanelsFields(deps = {}) {
    if (typeof deps.highlightResultItem === 'function') {
        highlightResultItem = deps.highlightResultItem;
    }
}

export function fieldOrderForDocType(docType) {
    const dt = String(docType || '').toLowerCase();
    if (dt === 'invoice') return INVOICE_FIELD_ORDER;
    if (dt === 'receipt') return RECEIPT_FIELD_ORDER;
    return [];
}

export function lineColumnsForDocType(docType) {
    const dt = String(docType || '').toLowerCase();
    if (dt === 'invoice') return INVOICE_LINE_COLUMNS;
    if (dt === 'receipt') return RECEIPT_LINE_COLUMNS;
    return [];
}

/** Enhanced form applies only to schema_version:2 fields_v2 of invoice/receipt (A.6). */
export function isEnhancedFieldsResult(result) {
    const view = (result && result.view) || {};
    const fieldsV2 = view.fields_v2;
    if (!fieldsV2 || typeof fieldsV2 !== 'object') return false;
    if (Number(fieldsV2.schema_version) !== 2) return false;
    return ENHANCED_DOC_TYPES.includes(String(fieldsV2.doc_type || '').toLowerCase());
}

/** Schema order first (hardcoded per domain), then any extra keys in data order; items excluded. */
export function orderedFieldNames(fields, docType) {
    const all = (fields && typeof fields === 'object') ? Object.keys(fields) : [];
    const ordered = [];
    const seen = new Set();
    for (const name of fieldOrderForDocType(docType)) {
        if (all.includes(name) && !seen.has(name)) {
            ordered.push(name);
            seen.add(name);
        }
    }
    for (const name of all) {
        if (name === 'items' || seen.has(name)) continue;
        ordered.push(name);
        seen.add(name);
    }
    return ordered;
}

/** Resolve the visual band/badge for one field_v2 entry (A.5). */
export function describeFieldState(field) {
    const f = (field && typeof field === 'object') ? field : {};
    const presence = String(f.presence || 'present');
    const rawConf = f.confidence;
    const conf = (rawConf === null || rawConf === undefined || rawConf === '')
        ? null
        : Number(rawConf);

    if (presence === 'not_present') {
        return {
            presence,
            badgeClass: 'gray',
            badgeText: 'NOT PRESENT',
            cardClass: 'not-present',
            note: 'NOT PRESENT',
            tooltip: 'document has no such field',
        };
    }
    if (presence === 'uncertain') {
        return {
            presence,
            badgeClass: 'yellow',
            badgeText: 'LOW CONFIDENCE',
            cardClass: 'uncertain',
            note: 'LOW CONFIDENCE',
            tooltip: '',
        };
    }
    if (conf === null || Number.isNaN(conf)) {
        return {
            presence: 'present',
            badgeClass: 'neutral',
            badgeText: '—',
            cardClass: 'present',
            note: '',
            tooltip: '',
        };
    }
    const pct = `${Math.round(conf * 100)}%`;
    if (conf >= FIELD_CONF_HIGH) {
        return { presence, badgeClass: 'green', badgeText: pct, cardClass: 'present', note: '', tooltip: '' };
    }
    if (conf >= FIELD_CONF_LOW) {
        return { presence, badgeClass: 'yellow', badgeText: pct, cardClass: 'present', note: '', tooltip: '' };
    }
    return { presence, badgeClass: 'red', badgeText: pct, cardClass: 'present', note: '', tooltip: '' };
}

/** HTML of one enhanced field card; idx = index in fields_v2.fields object key order (overlay id). */
export function renderFieldCard(name, field, idx) {
    const state = describeFieldState(field);
    const rawValue = field && field.value != null ? field.value : '';
    const valueText = Array.isArray(rawValue) ? '' : String(rawValue);
    const shown = valueText || '—';
    const titleAttr = state.tooltip ? ` title="${escapeHtml(state.tooltip)}"` : '';
    let html = `<div class="kie-field-card kie-field-card--enhanced kie-field-card--${state.cardClass}"`
        + ` data-field-index="${idx}" data-field-name="${escapeHtml(name)}"${titleAttr}>`;
    html += '<div class="kie-field-card-header">';
    html += `<span class="kie-field-name">${escapeHtml(String(name).toUpperCase())}</span>`;
    html += `<span class="kie-field-badge kie-field-badge--${state.badgeClass}">${escapeHtml(state.badgeText)}</span>`;
    html += '</div>';
    html += `<div class="kie-field-value">${escapeHtml(shown)}</div>`;
    if (state.note) {
        html += `<div class="kie-field-state-note">${escapeHtml(state.note)}</div>`;
    }
    html += '</div>';
    return html;
}

/** HTML of the LINE ITEMS panel (data-driven rows; yellow dot on row-count mismatch). */
export function renderLineItems(fields, docType, quality) {
    const itemsField = fields && fields.items && typeof fields.items === 'object' ? fields.items : null;
    const rows = itemsField && Array.isArray(itemsField.value) ? itemsField.value : [];
    if (!rows.length) {
        return '<div class="kie-line-items-empty">No line items detected</div>';
    }
    const columns = lineColumnsForDocType(docType);
    const declared = Number(quality && quality.kie_items_count);
    const mismatch = Number.isFinite(declared) && rows.length !== declared;
    const dotTitle = escapeHtml(`items row count ${rows.length} differs from quality.kie_items_count ${declared}`);

    let html = '<table class="kie-line-items-table"><thead><tr>';
    html += '<th class="kie-line-dot-col"></th>';
    columns.forEach((col) => { html += `<th>${escapeHtml(col.label)}</th>`; });
    html += '</tr></thead><tbody>';
    rows.forEach((row) => {
        const cells = (row && typeof row === 'object') ? row : {};
        html += '<tr>';
        html += `<td class="kie-line-dot-col">${mismatch ? `<span class="kie-line-dot" title="${dotTitle}"></span>` : ''}</td>`;
        columns.forEach((col) => {
            const cell = cells[col.key];
            const val = cell && typeof cell === 'object' ? cell.value : cell;
            html += `<td>${escapeHtml(val == null ? '' : String(val))}</td>`;
        });
        html += '</tr>';
    });
    html += '</tbody></table>';
    return html;
}

function bindFieldCardClicks(fieldsHost) {
    const cards = fieldsHost.querySelectorAll('.kie-field-card[data-field-index]');
    cards.forEach((card) => {
        card.addEventListener('click', () => {
            const idx = Number(card.dataset.fieldIndex);
            cards.forEach((other) => other.classList.toggle('kie-field-card-active', other === card));
            highlightResultItem('field', idx);
        });
    });
}

/** Update the FIELDS / LINE ITEMS panels; non-enhanced results fall back to the normal grid. */
export function updateContentFields(result) {
    const v2Host = document.getElementById('kieV2Panels');
    const fieldsHost = document.getElementById('contentFieldsV2');
    const itemsHost = document.getElementById('contentLineItems');
    const normalList = document.getElementById('contentFieldsList');
    if (!v2Host || !fieldsHost || !itemsHost) return;

    if (!isEnhancedFieldsResult(result)) {
        v2Host.classList.add('hidden');
        fieldsHost.innerHTML = '';
        itemsHost.innerHTML = '';
        if (normalList) normalList.classList.remove('hidden');
        return;
    }

    const view = result.view || {};
    const fieldsV2 = view.fields_v2 || {};
    const docType = String(fieldsV2.doc_type || '').toLowerCase();
    const fields = (fieldsV2.fields && typeof fieldsV2.fields === 'object') ? fieldsV2.fields : {};
    const objectOrder = Object.keys(fields);
    const names = orderedFieldNames(fields, docType);

    fieldsHost.innerHTML = names.map((name) => {
        const idx = objectOrder.indexOf(name);
        return renderFieldCard(name, fields[name], idx);
    }).join('') || '<div class="empty-state">No fields</div>';
    itemsHost.innerHTML = renderLineItems(fields, docType, result.quality);

    if (normalList) normalList.classList.add('hidden');
    v2Host.classList.remove('hidden');

    const fieldsBtn = document.getElementById('tabBtnFields');
    const fieldsView = document.getElementById('contentFieldsView');
    if (fieldsBtn) fieldsBtn.classList.remove('hidden');
    if (fieldsView) fieldsView.classList.remove('hidden');
    if (fieldsBtn && !fieldsBtn.classList.contains('active')) fieldsBtn.click();

    bindFieldCardClicks(fieldsHost);
}
