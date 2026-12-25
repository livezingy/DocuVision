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
 *
 * P2 stat-pill aggregation criteria (aligned with backend field_merge.py B3 functions,
 * which are defined but NOT wired into fields_v2_stats — pack-polish §0 correction):
 *   present / not_present counts and mean confidence mirror
 *   field_merge.presence_counts (:343) / mean_present_confidence (:357);
 *   fields count = top-level scalar fields (items excluded, FIELD_ORDER-consistent).
 * If the backend wires presence stats into fields_v2_stats later, switch the data
 * source here (small change; tracked as a pending note in the polish trace).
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
    { key: 'description', label: 'Description' },
    { key: 'quantity', label: 'Qty' },
    { key: 'unit', label: 'Unit' },
    { key: 'unit_price', label: 'Unit Price' },
    { key: 'tax', label: 'Tax' },
    { key: 'amount', label: 'Amount' },
];

export const RECEIPT_LINE_COLUMNS = [
    { key: 'description', label: 'Description' },
    { key: 'quantity', label: 'Qty' },
    { key: 'total_price', label: 'Total Price' },
];

/**
 * P7 (pack-polish): customer-facing friendly names, one-shot per domain; keys are
 * FIELD_ORDER-aligned. Runtime extended fields (query_fields) fall back to the
 * field's own `description`, then the raw snake_case name.
 */
export const FIELD_LABELS = {
    invoice: {
        invoice_number: 'Invoice Number',
        invoice_date: 'Invoice Date',
        due_date: 'Due Date',
        seller_name: 'Seller Name',
        seller_address: 'Seller Address',
        seller_tax_id: 'Seller Tax ID',
        buyer_name: 'Buyer Name',
        buyer_address: 'Buyer Address',
        buyer_tax_id: 'Buyer Tax ID',
        currency: 'Currency',
        subtotal: 'Subtotal',
        tax_total: 'Tax Total',
        total: 'Total',
        amount_due: 'Amount Due',
        payment_terms: 'Payment Terms',
        purchase_order: 'Purchase Order',
        previous_unpaid_balance: 'Previous Unpaid Balance',
        remittance_address: 'Remittance Address',
        billing_address: 'Billing Address',
        shipping_address: 'Shipping Address',
        service_address: 'Service Address',
        service_start_date: 'Service Start Date',
        service_end_date: 'Service End Date',
    },
    receipt: {
        receipt_number: 'Receipt Number',
        receipt_date: 'Receipt Date',
        merchant_name: 'Merchant Name',
        merchant_address: 'Merchant Address',
        merchant_phone: 'Merchant Phone',
        subtotal: 'Subtotal',
        tax: 'Tax',
        tip: 'Tip',
        suggested_tip_percent: 'Suggested Tip %',
        total: 'Total',
        payment_method: 'Payment Method',
        currency: 'Currency',
        transaction_type: 'Transaction Type',
        salesperson: 'Salesperson',
    },
};

/** Friendly display name: domain map -> field description (extended fields) -> raw name. */
export function fieldLabelFor(name, docType, field) {
    const dt = String(docType || '').toLowerCase();
    const map = FIELD_LABELS[dt];
    if (map && map[name]) return map[name];
    const description = field && typeof field === 'object' ? field.description : null;
    if (typeof description === 'string' && description.trim() !== '') return description.trim();
    return String(name);
}

let highlightResultItem = function () {};

/** Wire the D10 overlay linkage (app.js assembly). */
export function initResultPanelsFields(deps = {}) {
    if (typeof deps.highlightResultItem === 'function') {
        highlightResultItem = deps.highlightResultItem;
    }
}

/** P12 (pack-p2b-v1): card-side locate -- reuse the injected highlightResultItem
 * (card/rect active classes), then scroll the preview to the box and flash it
 * (transient .svg-field-flash, styles.css). DOM-level; no domain imports. */
function locateFieldInPreview(idx) {
    highlightResultItem('field', idx);
    const rect = document.querySelector(
        `.svg-field-annotation[data-element-type="field"][data-element-index="${String(idx)}"]`
    );
    if (!rect) return;
    if (typeof rect.scrollIntoView === 'function') {
        rect.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }
    rect.classList.remove('svg-field-flash');
    void rect.getBoundingClientRect();
    rect.classList.add('svg-field-flash');
    window.setTimeout(() => rect.classList.remove('svg-field-flash'), 2000);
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

/**
 * P2 frontend aggregation over fields_v2.fields (see module header for criteria).
 * Mirrors backend field_merge.py presence_counts / mean_present_confidence: only
 * presence === 'present' feeds the confidence mean; 'uncertain' counts toward the
 * total but neither pill.
 */
export function aggregateFieldStats(fields) {
    const source = (fields && typeof fields === 'object') ? fields : {};
    let present = 0;
    let notPresent = 0;
    let total = 0;
    let confSum = 0;
    let confCount = 0;
    for (const [name, field] of Object.entries(source)) {
        if (name === 'items' || !field || typeof field !== 'object') continue;
        total += 1;
        const presence = String(field.presence || 'present');
        if (presence === 'present') {
            present += 1;
            // Mirror backend mean_present_confidence: only real numbers feed the mean
            // (null / '' / non-numeric are excluded, Number(null)=0 must not count).
            const rawConf = field.confidence;
            if (rawConf != null && rawConf !== '' && Number.isFinite(Number(rawConf))) {
                confSum += Number(rawConf);
                confCount += 1;
            }
        } else if (presence === 'not_present') {
            notPresent += 1;
        }
    }
    return {
        present,
        notPresent,
        total,
        meanConfidence: confCount ? confSum / confCount : null,
    };
}

/** Resolve the visual band/badge for one field_v2 entry (A.5). */export function describeFieldState(field) {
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

/** HTML of one enhanced field card; idx = index in fields_v2.fields object key order (overlay id).
 * docType is optional (P7): when given, the header shows the friendly label.
 * P12 (pack-p2b-v1): present fields whose bbox carries regions get a ⊙ locate
 * button (card -> preview scroll + flash); bbox-less / not_present fields don't. */
export function renderFieldCard(name, field, idx, docType) {
    const state = describeFieldState(field);
    const rawValue = field && field.value != null ? field.value : '';
    const valueText = Array.isArray(rawValue) ? '' : String(rawValue);
    const shown = valueText || '—';
    const titleAttr = state.tooltip ? ` title="${escapeHtml(state.tooltip)}"` : '';
    const displayLabel = fieldLabelFor(name, docType, field);
    const bboxRegions = field && field.bbox && Array.isArray(field.bbox.regions)
        ? field.bbox.regions
        : [];
    const canLocate = (field && field.presence) === 'present' && bboxRegions.length > 0;
    let html = `<div class="kie-field-card kie-field-card--enhanced kie-field-card--${state.cardClass}"`
        + ` data-field-index="${idx}" data-field-name="${escapeHtml(name)}"${titleAttr}>`;
    html += '<div class="kie-field-card-header">';
    html += `<span class="kie-field-name">${escapeHtml(displayLabel)}</span>`;
    html += `<span class="kie-field-badge kie-field-badge--${state.badgeClass}">${escapeHtml(state.badgeText)}</span>`;
    if (canLocate) {
        html += `<button type="button" class="kie-field-locate" data-locate-index="${idx}"`
            + ` title="Locate in preview" aria-label="Locate ${escapeHtml(displayLabel)} in preview">⊙</button>`;
    }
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

/**
 * Package A: tables detected by the layout/table engine but not consumed by
 * fields_v2.fields.items. Exclusion criterion = header matches >=2 line-column
 * keys of the doc type AND data row count equals items.value.length.
 */
export function otherDetectedTables(result) {
    const tables = result && Array.isArray(result.tables) ? result.tables : [];
    const fieldsV2 = ((result && result.view) || {}).fields_v2 || {};
    const fields = (fieldsV2.fields && typeof fieldsV2.fields === 'object') ? fieldsV2.fields : {};
    const items = fields.items && Array.isArray(fields.items.value) ? fields.items.value : [];
    const lineKeys = lineColumnsForDocType(fieldsV2.doc_type).map((col) => col.key);
    if (!lineKeys.length) return [];
    return tables.filter((table) => {
        if (!table || typeof table !== 'object') return false;
        const data = Array.isArray(table.data) ? table.data : [];
        const header = data.length && Array.isArray(data[0])
            ? data[0].map((cell) => String(cell == null ? '' : cell).trim().toLowerCase())
            : [];
        const hits = lineKeys.filter((key) => header.includes(key)).length;
        return !(hits >= 2 && Math.max(0, data.length - 1) === items.length);
    });
}

/** HTML of the collapsed "Other Detected Tables (N)" section; '' when N=0. */
export function renderOtherTables(result) {
    const tables = otherDetectedTables(result);
    if (!tables.length) return '';
    const blocks = tables.map((table, idx) => {
        const data = Array.isArray(table.data) ? table.data : [];
        const rows = data.filter((row) => Array.isArray(row));
        const caption = `Table ${idx + 1}${table.id ? ` · ${table.id}` : ''}`;
        let body = '<div class="kie-other-table-empty">No cell data available</div>';
        if (rows.length) {
            const cols = rows.reduce((max, row) => Math.max(max, row.length), 0);
            body = '<table class="kie-other-table"><tbody>';
            rows.forEach((row, rowIdx) => {
                body += '<tr>';
                for (let c = 0; c < cols; c += 1) {
                    const text = escapeHtml(row[c] == null ? '' : String(row[c]));
                    body += rowIdx === 0 ? `<th>${text}</th>` : `<td>${text}</td>`;
                }
                body += '</tr>';
            });
            body += '</tbody></table>';
        }
        return `<div class="kie-other-table-item"><div class="kie-other-table-caption">${escapeHtml(caption)}</div>${body}</div>`;
    });
    return `<details class="kie-other-tables-details"><summary>Other Detected Tables (${tables.length})</summary>${blocks.join('')}</details>`;
}

/** Update the additive OTHER DETECTED TABLES panel (hidden when N=0 or non-enhanced). */
export function updateOtherTables(result) {
    const panel = document.getElementById('kieOtherTablesPanel');
    const host = document.getElementById('kieOtherTables');
    if (!panel || !host) return;
    const html = isEnhancedFieldsResult(result) ? renderOtherTables(result) : '';
    host.innerHTML = html;
    panel.classList.toggle('hidden', !html);
}

function bindFieldCardClicks(fieldsHost) {
    const cards = fieldsHost.querySelectorAll('.kie-field-card[data-field-index]');
    cards.forEach((card) => {
        card.addEventListener('click', () => {
            const idx = Number(card.dataset.fieldIndex);
            cards.forEach((other) => other.classList.toggle('kie-field-card-active', other === card));
            highlightResultItem('field', idx);
        });
        // P12: the ⊙ locate button locates + flashes the box in the preview;
        // stopPropagation keeps the card-level highlight binding out of it.
        const locateBtn = card.querySelector('.kie-field-locate[data-locate-index]');
        if (locateBtn) {
            locateBtn.addEventListener('click', (event) => {
                event.stopPropagation();
                locateFieldInPreview(locateBtn.dataset.locateIndex);
            });
        }
    });
}

/**
 * P-KIE-P3: switch the right panel between the enhanced five-segment direct
 * output (content sub-tab bar hidden + FIELDS view forced active) and the
 * legacy tabbed architecture (sub-tab bar restored). Judgment source stays
 * isEnhancedFieldsResult in this module - shell/ui.js neither imports nor
 * re-evaluates it (single-source invariant).
 */
export function setRightPanelMode(result) {
    const enhanced = isEnhancedFieldsResult(result);
    const subTabsBar = document.querySelector('.content-sub-tabs');
    if (subTabsBar) subTabsBar.classList.toggle('hidden', enhanced);
    if (!enhanced) return;

    document.querySelectorAll('.content-sub-tab').forEach((btn) => btn.classList.remove('active'));
    const fieldsBtn = document.getElementById('tabBtnFields');
    if (fieldsBtn) {
        fieldsBtn.classList.remove('hidden');
        fieldsBtn.classList.add('active');
    }

    const fieldsView = document.getElementById('contentFieldsView');
    document.querySelectorAll('.content-view').forEach((view) => {
        view.classList.remove('active');
        if (view === fieldsView) {
            view.classList.add('active');
            view.classList.remove('hidden');
        }
    });
}

/** Update the FIELDS / LINE ITEMS panels; non-enhanced results fall back to the normal grid. */
export function updateContentFields(result) {
    const v2Host = document.getElementById('kieV2Panels');
    const fieldsHost = document.getElementById('contentFieldsV2');
    const itemsHost = document.getElementById('contentLineItems');
    const normalList = document.getElementById('contentFieldsList');
    if (!v2Host || !fieldsHost || !itemsHost) return;

    setRightPanelMode(result);
    updateOtherTables(result);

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
        return renderFieldCard(name, fields[name], idx, docType);
    }).join('') || '<div class="empty-state">No fields</div>';
    itemsHost.innerHTML = renderLineItems(fields, docType, result.quality);

    if (normalList) normalList.classList.add('hidden');
    v2Host.classList.remove('hidden');

    bindFieldCardClicks(fieldsHost);
}
